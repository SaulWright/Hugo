// HugoFx.h - the effect processors of Hugo (all original code, MIT).
//
// Character section (before the Master FX, always in the signal):
//   TapeWobble   wow + flutter + drift on a short modulated delay (pitch movement of old tape)
//   Warmth       low shelf up, high shelf down, gentle asymmetric tube-like saturation
//   Grit         sample-rate and bit reduction, mixed in by amount, plus dust crackle
//
// Master FX chain, in this order, each with its own Mix:
//   TapeFx       tape saturation, head bump, age (band limit) and hiss
//   Distortion   Soft / Tube / Fuzz with a tone control
//   Glue         bus compressor: threshold, ratio, attack, release (incl. Auto), makeup
//   Spring       two dispersive spring tanks (allpass chains in a feedback delay)
//   Bbd          bucket-brigade style delay: dark, modulated, soft-clipped feedback

#pragma once

#include "mpc_plugin.h"
#include "dsp/math.h"
#include "dsp/biquad.h"
#include "dsp/delay_line.h"
#include "dsp/noise.h"
#include "dsp/onepole.h"

#include <cmath>

namespace hugo {

using namespace mpc::dsp;

// One-pole lowpass with a coefficient from Hz (cheap; set per block).
struct LP1
{
    float a = 1.0f, z = 0.0f;
    void set(float hz, float sr) { a = 1.0f - std::exp(-6.2831853f * clamp(hz, 5.0f, 0.45f * sr) / sr); }
    float process(float x) { z += a * (x - z); z = flushDenormal(z); return z; }
    void reset() { z = 0.0f; }
};

// ---------------------------------------------------------------------------
class TapeWobble
{
public:
    void prepare(float sr)
    {
        sr_ = sr;
        for (auto& d : dl_) d.prepare((int)(0.04f * sr) + 8);
        reset();
    }
    void reset()
    {
        for (auto& d : dl_) d.reset();
        wow_ = 0.0f; flut_ = 0.13f; drift_ = 0.0f; driftT_ = 0.0f; base_ = 1.0f;
    }
    // amount 0..1
    void process(float* L, float* R, int n, float amount)
    {
        const float wowInc = 0.55f / sr_, flutInc = 6.8f / sr_;
        const float baseTarget = (0.6f + amount * 7.0f) * 0.001f * sr_;
        const float wowDepth = amount * amount * 0.0032f * sr_;
        const float flutDepth = amount * 0.00022f * sr_;
        for (int i = 0; i < n; ++i)
        {
            if ((counter_++ & 255) == 0) driftT_ = rng_.nextBipolar();
            drift_ += 0.0004f * (driftT_ - drift_);
            base_ += 0.0005f * (baseTarget - base_);
            wow_ += wowInc; if (wow_ >= 1.0f) wow_ -= 1.0f;
            flut_ += flutInc * (1.0f + 0.2f * drift_); if (flut_ >= 1.0f) flut_ -= 1.0f;
            const float mod = wowDepth * (fastSin01(wow_) + 0.6f * drift_) + flutDepth * fastSin01(flut_);
            const float d = clamp(base_ + mod, 1.0f, 0.038f * sr_);
            dl_[0].write(L[i]); dl_[1].write(R[i]);
            L[i] = dl_[0].readLinear(d);
            R[i] = dl_[1].readLinear(d * 1.0007f);
        }
    }
private:
    DelayLine dl_[2];
    Xorshift32 rng_{0x51ED27u};
    float sr_ = 44100.0f, wow_ = 0.0f, flut_ = 0.0f, drift_ = 0.0f, driftT_ = 0.0f, base_ = 1.0f;
    uint32_t counter_ = 0;
};

// ---------------------------------------------------------------------------
class Warmth
{
public:
    void prepare(float sr) { sr_ = sr; reset(); last_ = -1.0f; }
    void reset() { lo_.reset(); hi_.reset(); dcL_.reset(); dcR_.reset(); }
    void process(float* L, float* R, int n, float amount)
    {
        if (amount != last_)
        {
            last_ = amount;
            lo_.setCoeffs(BiquadCoeffs::lowShelf(sr_, 180.0f, 0.7f, amount * 5.0f));
            hi_.setCoeffs(BiquadCoeffs::highShelf(sr_, 6500.0f, 0.7f, -amount * 6.0f));
        }
        if (amount <= 0.0001f) return;
        const float drive = 1.0f + amount * 2.5f, even = 0.18f * amount, comp = 1.0f / fastTanh(drive);
        dcL_.setCutoff(12.0f, sr_); dcR_.setCutoff(12.0f, sr_);
        for (int i = 0; i < n; ++i)
        {
            float l = L[i], r = R[i];
            lo_.process(l, r); hi_.process(l, r);
            l = fastTanh(drive * l + even * l * l) * comp;
            r = fastTanh(drive * r + even * r * r) * comp;
            L[i] = dcL_.process(l); R[i] = dcR_.process(r);
        }
    }
private:
    StereoBiquad lo_, hi_;
    OnePoleHP dcL_, dcR_;
    float sr_ = 44100.0f, last_ = -1.0f;
};

// ---------------------------------------------------------------------------
class Grit
{
public:
    void prepare(float sr) { sr_ = sr; reset(); }
    void reset() { holdL_ = holdR_ = 0.0f; phase_ = 0.0f; pop_ = 0.0f; popLp_.reset(); }
    void process(float* L, float* R, int n, float grit, float dust)
    {
        if (grit <= 0.0001f && dust <= 0.0001f) return;
        const float step = 1.0f / (1.0f + grit * grit * 7.0f);       // decimation
        const float bits = 16.0f - grit * 10.0f;
        const float q = std::pow(2.0f, bits - 1.0f), iq = 1.0f / q;
        const float popRate = dust * dust * 28.0f / sr_;
        popLp_.set(2500.0f, sr_);
        for (int i = 0; i < n; ++i)
        {
            phase_ += step;
            if (phase_ >= 1.0f)
            {
                phase_ -= 1.0f;
                holdL_ = std::round(L[i] * q) * iq;
                holdR_ = std::round(R[i] * q) * iq;
            }
            float l = L[i] + grit * (holdL_ - L[i]);
            float r = R[i] + grit * (holdR_ - R[i]);
            // dust: random pops and a faint crackle bed
            if (rng_.nextFloat() < popRate) pop_ = (0.25f + 0.75f * rng_.nextFloat()) * (rng_.nextFloat() < 0.5f ? -1.0f : 1.0f);
            const float crackle = popLp_.process(pop_ + rng_.nextBipolar() * 0.004f) * dust * 0.12f;
            pop_ *= 0.55f;
            L[i] = l + crackle; R[i] = r + crackle * 0.8f;
        }
    }
private:
    Xorshift32 rng_{0xD057u};
    LP1 popLp_;
    float sr_ = 44100.0f, holdL_ = 0.0f, holdR_ = 0.0f, phase_ = 0.0f, pop_ = 0.0f;
};

// ---------------------------------------------------------------------------
class TapeFx
{
public:
    void prepare(float sr) { sr_ = sr; reset(); last_ = -1.0f; }
    void reset() { bump_.reset(); lpL_.reset(); lpR_.reset(); hpL_.reset(); hpR_.reset(); pink_.reset(); }
    void process(float* L, float* R, int n, float mix, float drive, float age, float hiss)
    {
        if (mix <= 0.0001f) return;
        if (age != last_)
        {
            last_ = age;
            bump_.setCoeffs(BiquadCoeffs::peak(sr_, 95.0f, 0.9f, 2.5f));
            const float lpHz = 17000.0f * std::pow(0.2f, age);
            lpL_.set(lpHz, sr_); lpR_.set(lpHz, sr_);
            hpL_.setCutoff(25.0f + age * 110.0f, sr_); hpR_.setCutoff(25.0f + age * 110.0f, sr_);
        }
        const float g = 1.0f + drive * 5.0f, comp = 1.0f / std::sqrt(g);
        const float hissAmt = hiss * hiss * 0.03f;
        for (int i = 0; i < n; ++i)
        {
            float l = L[i], r = R[i];
            bump_.process(l, r);
            l = fastTanh(g * l) * comp * 1.2f; r = fastTanh(g * r) * comp * 1.2f;
            const float h = pink_.process() * hissAmt;
            l = hpL_.process(lpL_.process(l + h));
            r = hpR_.process(lpR_.process(r + h * 0.9f));
            L[i] += mix * (l - L[i]); R[i] += mix * (r - R[i]);
        }
    }
private:
    StereoBiquad bump_;
    LP1 lpL_, lpR_;
    OnePoleHP hpL_, hpR_;
    PinkNoise pink_;
    float sr_ = 44100.0f, last_ = -1.0f;
};

// ---------------------------------------------------------------------------
class Distortion
{
public:
    void prepare(float sr) { sr_ = sr; reset(); }
    void reset() { lpL_.reset(); lpR_.reset(); dcL_.reset(); dcR_.reset(); }
    void process(float* L, float* R, int n, float mix, float drive, float tone, int type)
    {
        if (mix <= 0.0001f) return;
        const float g = 1.0f + drive * drive * 30.0f;
        const float outGain = 1.0f / (1.0f + drive * 1.5f);
        const float hz = 700.0f * std::pow(18.0f, tone);
        lpL_.set(hz, sr_); lpR_.set(hz, sr_);
        dcL_.setCutoff(15.0f, sr_); dcR_.setCutoff(15.0f, sr_);
        for (int i = 0; i < n; ++i)
        {
            float l = shape(L[i] * g, type), r = shape(R[i] * g, type);
            l = dcL_.process(lpL_.process(l)) * outGain;
            r = dcR_.process(lpR_.process(r)) * outGain;
            L[i] += mix * (l - L[i]); R[i] += mix * (r - R[i]);
        }
    }
private:
    static float shape(float x, int type)
    {
        switch (type)
        {
            case 1:  return fastTanh(x + 0.3f * x * x * (x > 0.0f ? 1.0f : 0.4f)) * 0.9f;   // Tube: asymmetric
            case 2:  { const float y = clamp(x * 1.5f, -1.0f, 1.0f); return y - 0.15f * y * y * y; }   // Fuzz
            default: return softClip(x);                                                      // Soft
        }
    }
    LP1 lpL_, lpR_;
    OnePoleHP dcL_, dcR_;
    float sr_ = 44100.0f;
};

// ---------------------------------------------------------------------------
class Glue
{
public:
    void prepare(float sr) { sr_ = sr; reset(); }
    void reset() { env_ = 0.0f; slow_ = 0.0f; gr_ = 1.0f; }
    float gainReduction() const { return gr_; }
    // ratio index 0..2 = 2:1, 4:1, 10:1; attack index 0..5; release index 0..4 (4 = Auto)
    void process(float* L, float* R, int n, float mix, float threshDb, int ratioIdx, int atkIdx, int relIdx, float makeupDb)
    {
        if (mix <= 0.0001f) return;
        static const float ratios[3] = {2.0f, 4.0f, 10.0f};
        static const float atks[6] = {0.1f, 0.3f, 1.0f, 3.0f, 10.0f, 30.0f};
        static const float rels[4] = {100.0f, 300.0f, 600.0f, 1200.0f};
        const float ratio = ratios[clamp(ratioIdx, 0, 2)];
        const float aA = 1.0f - std::exp(-1.0f / (atks[clamp(atkIdx, 0, 5)] * 0.001f * sr_));
        const bool autoRel = relIdx >= 4;
        const float aR = 1.0f - std::exp(-1.0f / (rels[clamp(relIdx, 0, 3)] * 0.001f * sr_));
        const float aRf = 1.0f - std::exp(-1.0f / (0.08f * sr_)), aRs = 1.0f - std::exp(-1.0f / (1.2f * sr_));
        const float makeup = dbToGain(makeupDb);
        const float slope = 1.0f - 1.0f / ratio, knee = 6.0f;
        for (int i = 0; i < n; ++i)
        {
            const float l = L[i], r = R[i];
            const float x = std::fmax(std::fabs(l), std::fabs(r));
            if (x > env_) env_ += aA * (x - env_);
            else if (autoRel) { slow_ += aRs * (x - slow_); env_ += aRf * (std::fmax(x, slow_) - env_); }
            else env_ += aR * (x - env_);
            env_ = flushDenormal(env_);
            if ((i & 15) == 0)
            {
                const float db = gainToDb(env_ + 1e-9f);
                const float over = db - threshDb;
                float red = 0.0f;
                if (over > knee * 0.5f) red = over * slope;
                else if (over > -knee * 0.5f) { const float t = over + knee * 0.5f; red = slope * t * t / (2.0f * knee); }
                gr_ = dbToGain(-red);
            }
            const float g = gr_ * makeup;
            L[i] = l + mix * (l * g - l); R[i] = r + mix * (r * g - r);
        }
    }
private:
    float sr_ = 44100.0f, env_ = 0.0f, slow_ = 0.0f, gr_ = 1.0f;
};

// ---------------------------------------------------------------------------
class Spring
{
public:
    static constexpr int kAp = 12;
    void prepare(float sr)
    {
        sr_ = sr;
        const float lens[2] = {0.0371f, 0.0413f};
        for (int c = 0; c < 2; ++c) { len_[c] = (int)(lens[c] * sr); dl_[c].prepare(len_[c] + 8); }
        reset();
    }
    void reset()
    {
        for (int c = 0; c < 2; ++c) { dl_[c].reset(); lp_[c].reset(); hpIn_[c].reset(); hpOut_[c].reset(); for (int k = 0; k < kAp; ++k) ap_[c][k] = 0.0f; }
    }
    void process(float* L, float* R, int n, float mix, float decay, float tone, float drip)
    {
        if (mix <= 0.0001f) return;
        const float fb = 0.45f + 0.5f * decay;
        const float a = 0.45f + 0.35f * drip;                  // dispersion: the "boing"
        for (int c = 0; c < 2; ++c)
        {
            lp_[c].set(1800.0f * std::pow(4.0f, tone), sr_);
            hpIn_[c].setCutoff(160.0f, sr_); hpOut_[c].setCutoff(90.0f, sr_);
        }
        for (int i = 0; i < n; ++i)
        {
            const float in[2] = {L[i], R[i]};
            const float mono = 0.5f * (in[0] + in[1]);
            float out[2];
            for (int c = 0; c < 2; ++c)
            {
                float y = dl_[c].readInt(len_[c]);
                for (int k = 0; k < kAp; ++k)               // first-order allpass chain
                {
                    const float v = y - a * ap_[c][k];
                    const float o = a * v + ap_[c][k];
                    ap_[c][k] = flushDenormal(v);
                    y = o;
                }
                y = lp_[c].process(y);
                dl_[c].write(hpIn_[c].process(mono * 0.6f + (c ? 0.15f : -0.15f) * (in[0] - in[1])) + softClip(y * fb));
                out[c] = hpOut_[c].process(y);
            }
            L[i] = in[0] + mix * (out[0] * 1.4f - in[0] * 0.25f);
            R[i] = in[1] + mix * (out[1] * 1.4f - in[1] * 0.25f);
        }
    }
private:
    DelayLine dl_[2];
    int len_[2] = {1000, 1100};
    float ap_[2][kAp] = {};
    LP1 lp_[2];
    OnePoleHP hpIn_[2], hpOut_[2];
    float sr_ = 44100.0f;
};

// ---------------------------------------------------------------------------
class Bbd
{
public:
    void prepare(float sr)
    {
        sr_ = sr;
        for (auto& d : dl_) d.prepare((int)(1.1f * sr) + 16);
        reset();
    }
    void reset() { for (int c = 0; c < 2; ++c) { dl_[c].reset(); lpA_[c].reset(); lpB_[c].reset(); } phase_ = 0.0f; timeS_ = -1.0f; }
    void process(float* L, float* R, int n, float mix, float timeMs, float feedback, float tone, float mod)
    {
        if (mix <= 0.0001f) return;
        const float target = clamp(timeMs, 20.0f, 1000.0f) * 0.001f * sr_;
        if (timeS_ < 0.0f) timeS_ = target;
        // darker for longer times, like a real bucket-brigade chip clocked slower
        const float hz = clamp((2500.0f + 7000.0f * tone) * std::sqrt(250.0f / clamp(timeMs, 60.0f, 1000.0f)), 900.0f, 12000.0f);
        for (int c = 0; c < 2; ++c) { lpA_[c].set(hz, sr_); lpB_[c].set(hz * 1.3f, sr_); }
        const float fb = clamp(feedback, 0.0f, 0.95f);
        const float depth = mod * 0.0035f * sr_, inc = 0.55f / sr_;
        for (int i = 0; i < n; ++i)
        {
            timeS_ += 0.00015f * (target - timeS_);
            phase_ += inc; if (phase_ >= 1.0f) phase_ -= 1.0f;
            const float m = fastSin01(phase_) * depth;
            const float in[2] = {L[i], R[i]};
            float out[2];
            for (int c = 0; c < 2; ++c)
            {
                const float d = clamp(timeS_ * (c ? 1.031f : 1.0f) + (c ? -m : m), 2.0f, 1.05f * sr_);
                float y = dl_[c].readLinear(d);
                y = lpB_[c].process(lpA_[c].process(y));
                dl_[c].write(softClip(in[c] * 0.8f + y * fb + rng_.nextBipolar() * 0.00003f));
                out[c] = y;
            }
            L[i] = in[0] + mix * out[0];
            R[i] = in[1] + mix * out[1];
        }
    }
private:
    DelayLine dl_[2];
    LP1 lpA_[2], lpB_[2];
    Xorshift32 rng_{0xBBDu};
    float sr_ = 44100.0f, phase_ = 0.0f, timeS_ = -1.0f;
};

} // namespace hugo
