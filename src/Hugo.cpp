// Hugo - a felt piano for the MPC, by Sun of a Pitch.
//
// SPDX-License-Identifier: MIT (code). Samples: see README (Splendid Grand Piano, Public Domain).
//
// Signal flow
//
//   MIDI ─┬─ SAMPLER: 20 voices, 4 velocity layers (crossfaded), multisampled every ~3 semitones
//         │    each voice: two layer reads → hammer softening (attack) → FELT low-pass
//         │                (velocity + key tracked) → hold decay → release (dampers) → key pan
//         │
//         └─ NOISES (synthesised, original): fingernail clicks on the key tops, key bed thumps,
//              key-return clacks, sustain pedal thump + damper whoosh. All velocity dependent.
//
//   piano + noises ─ CHARACTER: TAPE (wow/flutter) ─ WARMTH ─ GRIT (+ DUST) ──┐ = "dry"
//                                                                              │
//   dry ─ MASTER FX: TAPE FX ─ DISTORTION ─ GLUE COMP ─ SPRING ─ BBD DELAY ───┘ = "wet"
//
//   out = dry * (1 - Master FX) + wet * Master FX  →  Volume  →  L/R
//
// Animation: two hidden parameters (Hugo Pose, Cat Pose) follow the playing so the panel picture
// can show Hugo pressing keys and the cat reacting. The panel also has an always-running idle loop.

#include "mpc_plugin.h"
#include "dsp/math.h"
#include "dsp/voice.h"
#include "dsp/biquad.h"
#include "dsp/noise.h"
#include "dsp/smoother.h"
#include "dsp/tempo.h"
#include "dsp/svf.h"
#include "HugoFx.h"

#include <cmath>
#include <cstring>
#include <memory>
#include <mutex>
#include <string>
#include <vector>

namespace {

using namespace mpc::dsp;

// Parameter order is permanent: only ever append.
enum P
{
    kVolume = 0, kSound, kMasterFx,
    // piano
    kFelt, kSoftness, kVelocity, kDecay, kRelease, kTune, kWidth,
    // noises
    kNails, kKeys, kPedal, kNailTone,
    // character
    kTape, kWarmth, kGrit, kDust,
    // tape fx
    kTapeMix, kTapeDrive, kTapeAge, kTapeHiss,
    // distortion
    kDistMix, kDistDrive, kDistTone, kDistType,
    // glue
    kGlueMix, kGlueThresh, kGlueRatio, kGlueAttack, kGlueRelease, kGlueMakeup,
    // spring
    kSpringMix, kSpringDecay, kSpringTone, kSpringDrip,
    // bbd
    kDelayMix, kDelayTime, kDelaySync, kDelayFb, kDelayTone, kDelayMod,
    // animation
    kAnim, kHugoPose, kCatPose,
    kNotesFrame,     // hidden: frame of the rising-notes film strip (0 = none)
    kNumParams
};

constexpr int kVoices = 20;
constexpr int kLayers = 4;
// 0 rest, 1 left, 2 right, 3 both, 4 both + lean (loud), 5 eyes closed (holding), 6/7 chilled by deep bass (nodding),
// 8/9 a tear for notes that are far too high (wells up, then rolls down)
constexpr int kHugoFrames = 10;
// 0 dozing, 1 ear twitch, 2 head up (loud), 3 looks at Hugo (pedal), 4/5 startled by very high notes (shaking)
constexpr int kCatFrames = 6;
constexpr int kNoteFrames = 25;   // 0 = no notes; 1..24 loop while playing
// Note names as the MPC shows them (C3 = MIDI 60): the cat is startled from C5 up, Hugo cries from C6 up,
// Hugo chills below C2.
constexpr int kHighNote = 84;     // C5
constexpr int kTearNote = 96;     // C6
constexpr int kLowNote = 48;      // C2

// ---------------------------------------------------------------------------
// The sample bank: 16-bit mono, shared by every instance in the process.
// ---------------------------------------------------------------------------
struct Zone { int root = 60; float rate = 44100.0f; std::vector<int16_t> pcm; };

struct Bank
{
    std::vector<Zone> zones[kLayers];
    int map[kLayers][128];          // zone index per layer and key (-1 = none close enough)
    bool ok = false;

    static bool loadWav16(const std::string& path, Zone& z)
    {
        std::vector<uint8_t> d;
        if (!mpc::readFile(path, d) || d.size() < 44 || std::memcmp(d.data(), "RIFF", 4) != 0) return false;
        auto u16 = [&](size_t p) { return (uint32_t)d[p] | ((uint32_t)d[p + 1] << 8); };
        auto u32 = [&](size_t p) { return u16(p) | (u16(p + 2) << 16); };
        uint32_t ch = 0, rate = 0, bits = 0;
        for (size_t p = 12; p + 8 <= d.size();)
        {
            const uint32_t len = u32(p + 4);
            const size_t body = p + 8;
            if (std::memcmp(d.data() + p, "fmt ", 4) == 0 && body + 16 <= d.size()) { ch = u16(body + 2); rate = u32(body + 4); bits = u16(body + 14); }
            else if (std::memcmp(d.data() + p, "data", 4) == 0)
            {
                if (ch != 1 || bits != 16) return false;
                const size_t bytes = std::min<size_t>(len, d.size() - body);
                z.pcm.resize(bytes / 2 + 2, 0);
                for (size_t i = 0; i < bytes / 2; ++i) z.pcm[i] = (int16_t)(d[body + 2 * i] | (d[body + 2 * i + 1] << 8));
                z.rate = (float)rate;
                return z.pcm.size() > 64;
            }
            p = body + len + (len & 1u);
        }
        return false;
    }

    void load()
    {
        std::string txt;
        if (!mpc::readTextFile(mpc::contentPath("Samples/map.txt"), txt)) return;
        static const char* names[kLayers] = {"PP", "MP", "MF", "FF"};
        size_t pos = 0;
        while (pos < txt.size())
        {
            size_t end = txt.find('\n', pos); if (end == std::string::npos) end = txt.size();
            const std::string line = txt.substr(pos, end - pos); pos = end + 1;
            char lay[8] = {0}, file[64] = {0}; int note = 0;
            if (std::sscanf(line.c_str(), "%7s %d %63s", lay, &note, file) != 3) continue;
            for (int l = 0; l < kLayers; ++l)
                if (std::strcmp(lay, names[l]) == 0)
                {
                    Zone z; z.root = note;
                    if (loadWav16(mpc::contentPath(std::string("Samples/") + file), z)) zones[l].push_back(std::move(z));
                }
        }
        int total = 0;
        for (int l = 0; l < kLayers; ++l)
        {
            total += (int)zones[l].size();
            for (int k = 0; k < 128; ++k)
            {
                int best = -1, bd = 999;
                for (int i = 0; i < (int)zones[l].size(); ++i)
                {
                    const int dd = std::abs(zones[l][i].root - k);
                    if (dd < bd || (dd == bd && zones[l][i].root > k)) { bd = dd; best = i; }   // prefer a root above: pitch down sounds better
                }
                map[l][k] = (bd <= 4 || k < 21 || k > 108) ? best : -1;
            }
        }
        ok = total > 0;
    }

    // The zone for (layer, key), falling back to the nearest layer that has one close by.
    const Zone* find(int layer, int key) const
    {
        key = clamp(key, 0, 127);
        for (int off = 0; off < kLayers; ++off)
            for (int s = -1; s <= 1; s += 2)
            {
                const int l = layer + (off == 0 ? 0 : s * off);
                if (l < 0 || l >= kLayers) continue;
                const int i = map[l][key];
                if (i >= 0) return &zones[l][(size_t)i];
                if (off == 0) break;
            }
        return nullptr;
    }

    static std::shared_ptr<Bank> shared()
    {
        static std::mutex m;
        static std::weak_ptr<Bank> cache;
        std::lock_guard<std::mutex> lock(m);
        std::shared_ptr<Bank> b = cache.lock();
        if (!b) { b = std::make_shared<Bank>(); std::memset(b->map, -1, sizeof(b->map)); b->load(); cache = b; }
        return b;
    }
};

// ---------------------------------------------------------------------------
// One piano voice.
// ---------------------------------------------------------------------------
struct Src
{
    const Zone* z = nullptr; double pos = 0.0; double inc = 1.0; float gain = 0.0f;
    float read()
    {
        if (!z) return 0.0f;
        const size_t n = z->pcm.size() - 2;
        if (pos >= (double)n) { z = nullptr; return 0.0f; }
        const size_t i = (size_t)pos; const float f = (float)(pos - (double)i);
        const float a = z->pcm[i], b = z->pcm[i + 1];
        pos += inc;
        return (a + f * (b - a)) * (1.0f / 32768.0f) * gain;
    }
};

struct Voice
{
    bool active = false, releasing = false;
    int note = 60; float vel = 0.0f;
    Src a, b;
    float env = 0.0f, attackInc = 1.0f, hold = 1.0f;
    float relMul = 0.999f, fastFade = 0.0f;
    float panL = 0.7f, panR = 0.7f;
    SVF felt;
    float age = 0.0f;   // seconds since note on
};

// ---------------------------------------------------------------------------
// A synthesised mechanical noise event (nail click, key thump, pedal...).
// noise → band-pass (freq, q) with an attack/decay envelope, plus a decaying sine "body".
// ---------------------------------------------------------------------------
struct NoiseEv
{
    bool on = false;
    int wait = 0;                  // samples of delay before it starts
    Biquad bp;
    float env = 0.0f, envTarget = 1.0f, atk = 1.0f, dec = 0.99f, amp = 0.0f;
    bool rising = true;
    float ph = 0.0f, phInc = 0.0f, sEnv = 0.0f, sDec = 0.99f, sAmp = 0.0f;
    float pl = 0.7f, pr = 0.7f;
};

// The six sounds. Values in parameter order from kMasterFx (index 2) up to kDelayMod.
struct SoundDef { const char* name; float v[kDelayMod - kMasterFx + 1]; };
//                          fx  felt soft vel dec  rel  tune wid | nail key ped ntone | tape warm grit dust | tmix tdrv tage this | dmix ddrv dton dtyp | cmix cthr crat catk crel cmak | smix sdec ston drip | bmix btim bsyn bfb  bton bmod
static const SoundDef kSounds[6] = {
    {"Felt Soft",    {100, 60, 45, 70, 75, 380, 0, 55,   30, 25, 30, 45,   12, 40,  0,  0,   30, 25, 20,  8,    0, 20, 60, 0,   40, -18, 0, 3, 4, 3,   20, 45, 45, 25,   0, 350, 0, 25, 40, 20}},
    {"Felt Close",   {100, 50, 30, 80, 60, 260, 0, 45,   80, 65, 55, 60,    8, 45,  0,  0,   25, 20, 10,  5,    0, 20, 60, 0,   55, -20, 1, 3, 4, 4,    8, 35, 50, 20,   0, 350, 0, 25, 40, 20}},
    {"Felt Tape",    {100, 62, 45, 70, 70, 380, 0, 55,   35, 30, 30, 45,   55, 55,  0,  5,   80, 50, 45, 30,   15, 25, 50, 1,   45, -20, 0, 3, 4, 3,   15, 45, 40, 25,   0, 350, 0, 25, 40, 20}},
    {"Felt Dust",    {100, 72, 50, 65, 60, 320, -6, 40,  35, 30, 25, 40,   40, 50, 45, 50,   70, 40, 75, 45,   25, 35, 40, 0,   60, -22, 1, 4, 4, 5,   10, 40, 35, 20,   0, 350, 0, 25, 40, 20}},
    {"Felt Room",    {100, 58, 45, 70, 85, 650, 0, 65,   35, 25, 35, 45,   15, 35,  0,  0,   25, 20, 15,  5,    0, 20, 60, 0,   35, -18, 0, 3, 4, 2,   55, 70, 50, 40,   0, 350, 0, 25, 40, 20}},
    {"Felt Lullaby", {100, 75, 60, 60, 80, 600, 0, 60,   25, 20, 30, 35,   30, 50,  0, 10,   40, 25, 35, 15,    0, 20, 60, 0,   35, -18, 0, 4, 4, 2,   25, 50, 40, 25,  45, 420, 13, 50, 35, 45}},
};

} // namespace

class Hugo : public mpc::Plugin
{
public:
    Hugo() : mpc::Plugin(makeInfo())
    {
        std::vector<std::string> sounds; for (const auto& s : kSounds) sounds.push_back(s.name);
        std::vector<std::string> sync = {"Off"}; for (const auto& d : divisionNames()) sync.push_back(d);

        addParam(mpc::floatParam ("volume",   "Volume",      -40.0f, 6.0f, -3.0f, "dB", 1));
        addParam(mpc::choiceParam("sound",    "Sound",       sounds, 0));
        addParam(mpc::floatParam ("masterfx", "Master FX",   0, 100, 100, "%", 0));
        // piano
        addParam(mpc::floatParam ("felt",     "Felt",        0, 100, 60, "%", 0));
        addParam(mpc::floatParam ("softness", "Softness",    0, 100, 45, "%", 0));
        addParam(mpc::floatParam ("velocity", "Velocity",    0, 100, 70, "%", 0));
        addParam(mpc::floatParam ("decay",    "Decay",       0, 100, 75, "%", 0));
        addParam(mpc::logParam   ("release",  "Release",     40.0f, 3000.0f, 380.0f, "ms", 0));
        addParam(mpc::floatParam ("tune",     "Tune",        -50, 50, 0, "ct", 0));
        addParam(mpc::floatParam ("width",    "Width",       0, 100, 55, "%", 0));
        // noises
        addParam(mpc::floatParam ("nails",    "Nails",       0, 100, 30, "%", 0));
        addParam(mpc::floatParam ("keys",     "Keys",        0, 100, 25, "%", 0));
        addParam(mpc::floatParam ("pedal",    "Pedal",       0, 100, 30, "%", 0));
        addParam(mpc::floatParam ("nailtone", "Nail Tone",   0, 100, 45, "%", 0));
        // character
        addParam(mpc::floatParam ("tape",     "Tape",        0, 100, 12, "%", 0));
        addParam(mpc::floatParam ("warmth",   "Warmth",      0, 100, 40, "%", 0));
        addParam(mpc::floatParam ("grit",     "Grit",        0, 100, 0, "%", 0));
        addParam(mpc::floatParam ("dust",     "Dust",        0, 100, 0, "%", 0));
        // tape fx
        addParam(mpc::floatParam ("tapemix",  "Tape Mix",    0, 100, 30, "%", 0));
        addParam(mpc::floatParam ("tapedrive","Tape Drive",  0, 100, 25, "%", 0));
        addParam(mpc::floatParam ("tapeage",  "Tape Age",    0, 100, 20, "%", 0));
        addParam(mpc::floatParam ("tapehiss", "Tape Hiss",   0, 100, 8, "%", 0));
        // distortion
        addParam(mpc::floatParam ("distmix",  "Dist Mix",    0, 100, 0, "%", 0));
        addParam(mpc::floatParam ("distdrive","Dist Drive",  0, 100, 20, "%", 0));
        addParam(mpc::floatParam ("disttone", "Dist Tone",   0, 100, 60, "%", 0));
        addParam(mpc::choiceParam("disttype", "Dist Type",   {"Soft", "Tube", "Fuzz"}, 0));
        // glue
        addParam(mpc::floatParam ("gluemix",  "Glue Mix",    0, 100, 40, "%", 0));
        addParam(mpc::floatParam ("gluethr",  "Glue Thresh",   -40, 0, -18, "dB", 1));
        addParam(mpc::choiceParam("glueratio","Ratio",       {"2:1", "4:1", "10:1"}, 0));
        addParam(mpc::choiceParam("glueatk",  "Glue Atk",      {"0.1 ms", "0.3 ms", "1 ms", "3 ms", "10 ms", "30 ms"}, 3));
        addParam(mpc::choiceParam("gluerel",  "Glue Rel",     {"0.1 s", "0.3 s", "0.6 s", "1.2 s", "Auto"}, 4));
        addParam(mpc::floatParam ("gluemake", "Makeup",      0, 18, 3, "dB", 1));
        // spring
        addParam(mpc::floatParam ("springmix","Spring Mix",  0, 100, 20, "%", 0));
        addParam(mpc::floatParam ("springdec","Spring Dec",  0, 100, 45, "%", 0));
        addParam(mpc::floatParam ("springtone","Spring Tone",0, 100, 45, "%", 0));
        addParam(mpc::floatParam ("springdrip","Drip",       0, 100, 25, "%", 0));
        // bbd delay
        addParam(mpc::floatParam ("delaymix", "Delay Mix",   0, 100, 0, "%", 0));
        addParam(mpc::logParam   ("delaytime","Delay Time",  40.0f, 1000.0f, 350.0f, "ms", 0));
        addParam(mpc::choiceParam("delaysync","Delay Sync",  sync, 0));
        addParam(mpc::floatParam ("delayfb",  "Feedback",    0, 95, 25, "%", 0));
        addParam(mpc::floatParam ("delaytone","Delay Tone",  0, 100, 40, "%", 0));
        addParam(mpc::floatParam ("delaymod", "Delay Mod",   0, 100, 20, "%", 0));
        // animation
        addParam(mpc::boolParam  ("anim",     "Animation",   true));
        mpc::Param hp = mpc::intParam("hugopose", "Hugo Pose", 0, kHugoFrames - 1, 0); hp.automatable = false; addParam(hp);
        mpc::Param cp = mpc::intParam("catpose",  "Cat Pose",  0, kCatFrames - 1, 0);  cp.automatable = false; addParam(cp);
        mpc::Param np = mpc::intParam("notesframe", "Notes Anim", 0, kNoteFrames - 1, 0); np.automatable = false; addParam(np);

        for (int s = 0; s < 6; ++s)
        {
            std::vector<float> v((size_t)kNumParams, 0.0f);
            v[kVolume] = -3.0f; v[kSound] = (float)s;
            for (int k = kMasterFx; k <= kDelayMod; ++k) v[(size_t)k] = kSounds[s].v[k - kMasterFx];
            v[kAnim] = 1.0f;
            addProgram(kSounds[s].name, v);
        }

        bank_ = Bank::shared();
        lastSound_ = 0;
    }

    // Choosing a Sound on the MAIN page loads its settings (like picking a program).
    void parameterChanged(int index, float plain) override
    {
        if (index != kSound || applying_) return;
        const int s = clamp((int)std::lround(plain), 0, 5);
        if (s == lastSound_) return;
        lastSound_ = s;
        applying_ = true;
        for (int k = kMasterFx; k <= kDelayMod; ++k) { set(k, kSounds[s].v[k - kMasterFx]); notifyHostParameterChanged(k); }
        applying_ = false;
    }

    void prepare(double sampleRate, int) override
    {
        sr_ = (float)sampleRate;
        for (Voice& v : voices_) v.felt.setSampleRate(sampleRate);
        wobble_.prepare(sr_); warmth_.prepare(sr_); grit_.prepare(sr_);
        tapeFx_.prepare(sr_); dist_.prepare(sr_); glue_.prepare(sr_); spring_.prepare(sr_); bbd_.prepare(sr_);
        volume_.setTime(30.0f, sampleRate); mfx_.setTime(30.0f, sampleRate);
        reset();
    }

    void reset() override
    {
        for (Voice& v : voices_) { v.active = false; v.felt.reset(); }
        for (NoiseEv& e : noise_) e.on = false;
        alloc_.reset();
        wobble_.reset(); warmth_.reset(); grit_.reset(); tapeFx_.reset(); dist_.reset(); glue_.reset(); spring_.reset(); bbd_.reset();
        volume_.snap(dbToGain(get(kVolume))); mfx_.snap(get(kMasterFx) * 0.01f);
        hugoHold_ = catHold_ = 0; hugoPose_ = catPose_ = 0; pedalDown_ = false;
        startle_ = startleClock_ = chill_ = chillClock_ = tear_ = tearClock_ = 0; highHit_ = lowHit_ = tearHit_ = false;
        notesActive_ = notesClock_ = notesFrame_ = notesShown_ = 0;
    }

    void process(mpc::ProcessContext& ctx) override
    {
        const int n = ctx.numFrames;
        float* outL = ctx.outputs[0];
        float* outR = ctx.numOutputs > 1 ? ctx.outputs[1] : nullptr;
        if (!outL) return;

        // block-rate settings
        const float felt = get(kFelt) * 0.01f, soft = get(kSoftness) * 0.01f;
        const float relMs = get(kRelease);
        relMul_ = std::exp(-1.0f / (relMs * 0.001f * sr_ * 0.35f));
        const float decayAmt = get(kDecay) * 0.01f;
        const float holdTau = 0.7f * std::pow(45.0f, decayAmt);                // 0.7 s .. 31 s extra decay
        holdMul_ = decayAmt >= 0.999f ? 1.0f : std::exp(-1.0f / (holdTau * sr_));
        tuneRatio_ = std::pow(2.0f, get(kTune) / 1200.0f);
        const float feltBase = 12000.0f * std::pow(650.0f / 12000.0f, felt);
        attackSamples_ = (0.4f + soft * 22.0f) * 0.001f * sr_;

        int ev = 0;
        int pos = 0;
        while (pos < n)
        {
            while (ev < ctx.numMidiEvents && ctx.midi[ev].sampleOffset <= pos) handleMidi(ctx.midi[ev++]);
            int end = n;
            if (ev < ctx.numMidiEvents) end = clamp(ctx.midi[ev].sampleOffset, pos + 1, n);
            render(outL + pos, outR ? outR + pos : nullptr, end - pos, feltBase);
            pos = end;
        }
        while (ev < ctx.numMidiEvents) handleMidi(ctx.midi[ev++]);

        float tmpR[1];
        float* R = outR ? outR : tmpR;
        if (!outR) return;   // the MPC always gives stereo; mono hosts just get the dry piano

        // character
        wobble_.process(outL, R, n, get(kTape) * 0.01f);
        warmth_.process(outL, R, n, get(kWarmth) * 0.01f);
        grit_.process(outL, R, n, get(kGrit) * 0.01f, get(kDust) * 0.01f);

        // master fx: keep the dry signal for the Master FX blend
        const int m = std::min(n, kMaxBlock);
        std::memcpy(dryL_, outL, sizeof(float) * (size_t)m);
        std::memcpy(dryR_, R, sizeof(float) * (size_t)m);
        tapeFx_.process(outL, R, n, get(kTapeMix) * 0.01f, get(kTapeDrive) * 0.01f, get(kTapeAge) * 0.01f, get(kTapeHiss) * 0.01f);
        dist_.process(outL, R, n, get(kDistMix) * 0.01f, get(kDistDrive) * 0.01f, get(kDistTone) * 0.01f, getInt(kDistType));
        glue_.process(outL, R, n, get(kGlueMix) * 0.01f, get(kGlueThresh), getInt(kGlueRatio), getInt(kGlueAttack), getInt(kGlueRelease), get(kGlueMakeup));
        spring_.process(outL, R, n, get(kSpringMix) * 0.01f, get(kSpringDecay) * 0.01f, get(kSpringTone) * 0.01f, get(kSpringDrip) * 0.01f);
        float dt = get(kDelayTime);
        const int sync = getInt(kDelaySync);
        if (sync > 0) dt = beatsToSeconds(divisionBeats(sync - 1), ctx.transport.tempoValid ? ctx.transport.bpm : 120.0) * 1000.0f;
        bbd_.process(outL, R, n, get(kDelayMix) * 0.01f, dt, get(kDelayFb) * 0.01f, get(kDelayTone) * 0.01f, get(kDelayMod) * 0.01f);

        volume_.setTarget(dbToGain(get(kVolume)));
        mfx_.setTarget(get(kMasterFx) * 0.01f);
        for (int i = 0; i < n; ++i)
        {
            const float w = mfx_.process(), g = volume_.process();
            const float dl = i < m ? dryL_[i] : outL[i], dr = i < m ? dryR_[i] : R[i];
            outL[i] = sanitize(hardClip((dl + w * (outL[i] - dl)) * g, 2.0f));
            R[i]    = sanitize(hardClip((dr + w * (R[i] - dr)) * g, 2.0f));
        }

        updateAnimation(n);
    }

    bool formatValue(int index, float plain, std::string& out) override
    {
        if (index == kDelayTime && getInt(kDelaySync) > 0) { out = "Sync"; return true; }
        (void)plain; return false;
    }

private:
    static constexpr int kMaxBlock = 4096;

    // ------------------------------------------------------------------ MIDI
    void handleMidi(const mpc::MidiEvent& e)
    {
        if (e.isNoteOn()) noteOn(e.note(), e.velocity());
        else if (e.isNoteOff())
        {
            const int v = alloc_.noteOff(e.note());
            if (v >= 0) voices_[v].releasing = true;
            keyUpNoise(e.note());
        }
        else if (e.isController() && e.controller() == 64)
        {
            const bool down = e.controllerValue() >= 64;
            if (down != pedalDown_) { pedalDown_ = down; pedalNoise(down); }
            alloc_.setSustain(down, [&](int v) { voices_[v].releasing = true; });
        }
        else if (e.isPitchBend()) alloc_.setPitchBend(e.pitchBend());
        if (e.isAllNotesOff()) alloc_.allNotesOff([&](int v) { voices_[v].releasing = true; });
    }

    void noteOn(int note, int velocity)
    {
        const float vel = clamp(velocity / 127.0f, 0.0f, 1.0f);
        // the same key struck again: fade the old string quickly (a piano re-strikes the same string)
        for (int i = 0; i < kVoices; ++i)
            if (voices_[i].active && voices_[i].note == note && !voices_[i].releasing) { voices_[i].releasing = true; voices_[i].fastFade = 1.0f; }
            else if (voices_[i].active && voices_[i].note == note) voices_[i].fastFade = 1.0f;

        const int vi = alloc_.noteOn(note, velocity);
        Voice& v = voices_[vi];
        v.active = true; v.releasing = false; v.fastFade = 0.0f;
        v.note = note; v.vel = vel; v.env = 0.0f; v.hold = 1.0f; v.age = 0.0f;
        v.felt.reset();

        const float lp = vel * (kLayers - 1);
        const int la = clamp((int)lp, 0, kLayers - 2);
        const float t = lp - (float)la;
        const float sens = get(kVelocity) * 0.01f;
        const float amp = (1.0f - sens) * 0.55f + sens * (0.12f + 0.88f * std::pow(vel, 1.3f));
        setSrc(v.a, la, note, amp * (1.0f - t));
        setSrc(v.b, la + 1, note, amp * t);
        v.attackInc = 1.0f / std::fmax(1.0f, attackSamples_ * (1.0f - 0.6f * vel));

        float pan = clamp((note - 64) / 40.0f, -1.0f, 1.0f) * get(kWidth) * 0.01f * 0.85f;
        equalPowerPan(pan, v.panL, v.panR);

        keyDownNoise(note, vel, pan);

        // animation
        if (note < 60) leftHit_ = true; else rightHit_ = true;
        if (note >= kHighNote) highHit_ = true;
        if (note >= kTearNote) tearHit_ = true;
        if (note < kLowNote) lowHit_ = true;
        if (vel > loudest_) loudest_ = vel;
        notesActive_ = (int)(1.5f * sr_);
    }

    void setSrc(Src& s, int layer, int note, float gain)
    {
        s.z = (bank_ && bank_->ok && gain > 0.0005f) ? bank_->find(layer, note) : nullptr;
        if (!s.z) return;
        s.pos = 0.0; s.gain = gain;
        s.inc = std::pow(2.0, (note - s.z->root) / 12.0) * (double)(s.z->rate / sr_);
    }

    // ---------------------------------------------------------------- noises
    NoiseEv* freeNoise()
    {
        NoiseEv* best = &noise_[0];
        for (NoiseEv& e : noise_) { if (!e.on) return &e; if (e.env + e.sEnv < best->env + best->sEnv) best = &e; }
        return best;
    }

    void fire(float hz, float q, float atkMs, float decMs, float amp, float sineHz, float sineDecMs, float sineAmp, float pan, float delayMs)
    {
        if (amp <= 0.00001f && sineAmp <= 0.00001f) return;
        NoiseEv& e = *freeNoise();
        e.on = true; e.wait = (int)(delayMs * 0.001f * sr_);
        e.bp.reset(); e.bp.setCoeffs(BiquadCoeffs::bandpass(sr_, hz, q));
        e.env = 0.0f; e.rising = true;
        e.atk = 1.0f / std::fmax(1.0f, atkMs * 0.001f * sr_);
        e.dec = std::exp(-1.0f / std::fmax(1.0f, decMs * 0.001f * sr_));
        e.amp = amp;
        e.ph = 0.0f; e.phInc = sineHz / sr_; e.sEnv = sineAmp; e.sAmp = 1.0f;
        e.sDec = std::exp(-1.0f / std::fmax(1.0f, sineDecMs * 0.001f * sr_));
        equalPowerPan(pan, e.pl, e.pr);
    }

    void keyDownNoise(int note, float vel, float pan)
    {
        const float nails = get(kNails) * 0.01f, keys = get(kKeys) * 0.01f, tone = get(kNailTone) * 0.01f;
        const float r1 = rng_.nextFloat(), r2 = rng_.nextFloat();
        const float nv = std::pow(vel, 1.2f);
        // fingernail on the key top: a bright tick, sometimes a tiny double tick
        const float nailHz = (2200.0f + 3600.0f * tone) * (0.85f + 0.3f * r1);
        fire(nailHz, 2.2f, 0.15f, 2.5f + 2.0f * r2, nails * nv * 1.8f, nailHz * 0.62f, 1.6f, nails * nv * 0.18f, pan, 0.0f);
        if (r2 < 0.45f) fire(nailHz * 1.25f, 3.0f, 0.1f, 1.6f, nails * nv * 0.7f, 0.0f, 1.0f, 0.0f, pan, 1.5f + 3.0f * r1);
        // key hits the key bed: woody thump, a little after the hammer
        fire(260.0f + 80.0f * r1, 0.9f, 1.0f, 18.0f, keys * vel * 0.55f, 120.0f + 40.0f * r2 + (note - 60) * 0.6f, 28.0f, keys * vel * 0.10f, pan * 0.6f, 6.0f + 4.0f * r2);
    }

    void keyUpNoise(int note)
    {
        const float keys = get(kKeys) * 0.01f;
        const float r = rng_.nextFloat();
        const float pan = clamp((note - 64) / 40.0f, -1.0f, 1.0f) * get(kWidth) * 0.01f * 0.6f;
        fire(1400.0f + 500.0f * r, 1.6f, 0.3f, 7.0f, keys * 0.18f, 0.0f, 1.0f, 0.0f, pan, 0.0f);       // key return clack
        fire(1800.0f, 0.6f, 6.0f, 45.0f, keys * 0.05f, 0.0f, 1.0f, 0.0f, pan, 8.0f);                    // damper felt touching the string
    }

    void pedalNoise(bool down)
    {
        const float pedal = get(kPedal) * 0.01f;
        if (down)
        {
            fire(140.0f, 0.8f, 2.0f, 35.0f, pedal * 0.55f, 75.0f, 70.0f, pedal * 0.16f, 0.0f, 0.0f);   // pedal thump
            fire(700.0f, 0.5f, 25.0f, 220.0f, pedal * 0.10f, 0.0f, 1.0f, 0.0f, 0.0f, 10.0f);          // dampers lift: soft whoosh
            pedalHit_ = true;
        }
        else
        {
            fire(900.0f, 0.5f, 10.0f, 160.0f, pedal * 0.08f, 0.0f, 1.0f, 0.0f, 0.0f, 0.0f);           // dampers fall
            fire(180.0f, 0.9f, 1.0f, 25.0f, pedal * 0.35f, 95.0f, 40.0f, pedal * 0.08f, 0.0f, 12.0f);  // pedal returns
        }
    }

    // ---------------------------------------------------------------- render
    void render(float* L, float* R, int n, float feltBase)
    {
        const float dtBlock = (float)n / sr_;
        for (int vi = 0; vi < kVoices; ++vi)
        {
            Voice& v = voices_[vi];
            if (!v.active) continue;
            // felt: darker for soft notes and low keys; the brightness fades a little after the strike
            const float bright = 1.0f + 0.6f * std::exp(-v.age * 3.0f);
            const float cut = feltBase * (0.45f + 1.1f * v.vel) * std::pow(2.0f, (v.note - 60) / 30.0f) * bright;
            v.felt.set(clamp(cut, 120.0f, 0.45f * sr_), 0.05f);
            const double bend = (double)(tuneRatio_ * alloc_.bendRatio());
            const double ia = v.a.inc, ib = v.b.inc;
            v.a.inc = ia * bend; v.b.inc = ib * bend;
            const float fadeMul = 0.9985f;     // ~15 ms for re-struck notes
            for (int i = 0; i < n; ++i)
            {
                if (v.env < 1.0f && !v.releasing) { v.env += v.attackInc; if (v.env > 1.0f) v.env = 1.0f; }
                if (v.releasing) v.env *= relMul_;
                if (v.fastFade > 0.0f) v.env *= fadeMul;
                v.hold *= holdMul_;
                const float s = (v.a.read() + v.b.read()) * v.env * v.hold;
                float lp, bp, hp; v.felt.processAll(s, lp, bp, hp);
                L[i] += lp * v.panL;
                if (R) R[i] += lp * v.panR;
            }
            v.a.inc = ia; v.b.inc = ib;
            v.age += dtBlock;
            if ((v.releasing && v.env < 0.0002f) || (!v.a.z && !v.b.z) || v.hold < 0.0002f)
            {
                v.active = false;
                alloc_.voiceFinished(vi);
            }
        }
        for (NoiseEv& e : noise_)
        {
            if (!e.on) continue;
            for (int i = 0; i < n; ++i)
            {
                if (e.wait > 0) { --e.wait; continue; }
                if (e.rising) { e.env += e.atk; if (e.env >= 1.0f) { e.env = 1.0f; e.rising = false; } }
                else e.env *= e.dec;
                const float nz = e.bp.process(rng_.nextBipolar()) * e.env * e.amp;
                e.ph += e.phInc; if (e.ph >= 1.0f) e.ph -= 1.0f;
                const float body = e.phInc > 0.0f ? fastSin01(e.ph) * e.sEnv : 0.0f;
                e.sEnv *= e.sDec;
                const float x = nz + body;
                L[i] += x * e.pl;
                if (R) R[i] += x * e.pr;
            }
            if (e.wait <= 0 && !e.rising && e.env < 0.0005f && e.sEnv < 0.0005f) e.on = false;
        }
    }

    // ------------------------------------------------------------- animation
    void updateAnimation(int n)
    {
        int hp = 0, cp = 0;
        if (getBool(kAnim))
        {
            const int holdS = (int)(0.16f * sr_), catS = (int)(0.6f * sr_);
            if (leftHit_ || rightHit_)
            {
                hugoTarget_ = (leftHit_ && rightHit_) ? (loudest_ > 0.8f ? 4 : 3) : (leftHit_ ? 1 : 2);
                if (loudest_ > 0.85f) hugoTarget_ = 4;
                hugoHold_ = holdS;
                catTarget_ = loudest_ > 0.8f ? 2 : 1;
                catHold_ = catS;
            }
            if (pedalHit_) { catTarget_ = 3; catHold_ = catS; }
            if (highHit_) { startle_ = (int)(1.2f * sr_); startleClock_ = 0; }
            if (lowHit_) chill_ = (int)(1.6f * sr_);
            if (tearHit_) { tear_ = (int)(1.8f * sr_); tearClock_ = 0; }
            leftHit_ = rightHit_ = pedalHit_ = highHit_ = lowHit_ = tearHit_ = false; loudest_ = 0.0f;

            if (hugoHold_ > 0) { hugoHold_ -= n; hp = hugoTarget_; }
            else hp = alloc_.numActive() > 0 && anyHeld() ? 5 : 0;
            if (catHold_ > 0) { catHold_ -= n; cp = catTarget_; }

            // deep bass: Hugo leans back with heavy lids and nods slowly (~0.4 s per nod) while a low
            // note is held, and a little after
            if (lowHeld()) chill_ = std::max(chill_, (int)(0.8f * sr_));
            if (chill_ > 0)
            {
                chill_ -= n; chillClock_ += n;
                hp = 6 + (int)(chillClock_ / (0.4f * sr_)) % 2;
            }
            else chillClock_ = 0;

            // far too high: a tear wells up (0.5 s), then rolls down; wins over everything else
            if (tear_ > 0)
            {
                tear_ -= n; tearClock_ += n;
                hp = tearClock_ < (int)(0.5f * sr_) ? 8 : 9;
            }

            // very high notes: the cat jumps, fur up, and shakes (frames 4/5 at ~8 Hz), then stares
            if (startle_ > 0)
            {
                startle_ -= n; startleClock_ += n;
                cp = startleClock_ < (int)(0.75f * sr_) ? 4 + (int)(startleClock_ / (0.06f * sr_)) % 2 : 4;
            }
        }
        // rising notes: run while playing (and 1.5 s after the last note), finish the loop, then vanish
        int nf = 0;
        if (getBool(kAnim))
        {
            if (notesActive_ > 0) notesActive_ -= n;
            if (notesActive_ > 0 || notesFrame_ != 0)
            {
                notesClock_ += n;
                const int step = (int)(sr_ / 14.0f);
                while (notesClock_ >= step)
                {
                    notesClock_ -= step;
                    notesFrame_ = notesFrame_ + 1;
                    if (notesFrame_ >= kNoteFrames) notesFrame_ = notesActive_ > 0 ? 1 : 0;
                    if (notesFrame_ == 0) break;
                }
            }
            nf = notesFrame_;
        }
        else notesFrame_ = 0;
        // The MPC draws the film strips from the parameter values it knows, so every change is also
        // reported to the host (audioMasterAutomate). Only on a change, at most ~14 times a second for
        // the notes and a few times a second for the poses. The parameters are not automatable, so
        // the host does not record them.
        if (nf != notesShown_) { notesShown_ = nf; set(kNotesFrame, (float)nf); notifyHostParameterChanged(kNotesFrame); }
        if (hp != hugoPose_) { hugoPose_ = hp; set(kHugoPose, (float)hp); notifyHostParameterChanged(kHugoPose); }
        if (cp != catPose_)  { catPose_ = cp;  set(kCatPose, (float)cp); notifyHostParameterChanged(kCatPose); }
    }
    bool anyHeld() const { for (int i = 0; i < kVoices; ++i) if (alloc_.isHeld(i)) return true; return false; }
    bool lowHeld() const
    {
        for (int i = 0; i < kVoices; ++i)
            if (alloc_.isHeld(i) && voices_[i].active && voices_[i].note < kLowNote) return true;
        return false;
    }

    static mpc::PluginInfo makeInfo()
    {
        mpc::PluginInfo info;
        info.name         = "Hugo";
        info.vendor       = "Sun of a Pitch";
        info.uniqueId     = MPC_FOURCC('S', '7', 'P', '2');
        info.version      = 1001;
        info.isInstrument = true;
        info.numInputs    = 0;
        info.numOutputs   = 2;
        info.tailSamples  = 0;
        return info;
    }

    std::shared_ptr<Bank> bank_;
    Voice voices_[kVoices];
    NoiseEv noise_[16];
    VoiceAllocator<kVoices> alloc_;
    Xorshift32 rng_{0x4A60u};
    hugo::TapeWobble wobble_; hugo::Warmth warmth_; hugo::Grit grit_;
    hugo::TapeFx tapeFx_; hugo::Distortion dist_; hugo::Glue glue_; hugo::Spring spring_; hugo::Bbd bbd_;
    Smoother volume_, mfx_;
    float dryL_[kMaxBlock] = {}, dryR_[kMaxBlock] = {};
    float sr_ = 44100.0f, relMul_ = 0.999f, holdMul_ = 1.0f, tuneRatio_ = 1.0f, attackSamples_ = 100.0f;
    int lastSound_ = 0; bool applying_ = false; bool pedalDown_ = false;
    bool leftHit_ = false, rightHit_ = false, pedalHit_ = false; float loudest_ = 0.0f;
    bool highHit_ = false, lowHit_ = false, tearHit_ = false;
    int startle_ = 0, startleClock_ = 0, chill_ = 0, chillClock_ = 0, tear_ = 0, tearClock_ = 0;
    int notesActive_ = 0, notesClock_ = 0, notesFrame_ = 0, notesShown_ = 0;
    int hugoTarget_ = 0, catTarget_ = 0, hugoHold_ = 0, catHold_ = 0, hugoPose_ = 0, catPose_ = 0;
};

MPC_PLUGIN_ENTRY(Hugo)
