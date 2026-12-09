# Santa 2027 soundtrack: a music-box and sleigh-bell arrangement of "Jingle Bells"
# (J. L. Pierpont, 1857, public domain), synthesized from scratch, 29 s, plus sound
# effects timed to the animation beats. Pure numpy; deterministic. Usage: music.py out.wav
import sys, wave, numpy as np
SR = 48000; DUR = 29.0; N = int(SR * DUR)
rng = np.random.default_rng(2027)
L = np.zeros(N); R = np.zeros(N)
BPM = 64 / DUR * 60; Q = 60 / BPM  # 64 beats of chorus fill the 29 s exactly
NOTE = {'G3': 55, 'A3': 57, 'B3': 59, 'C4': 60, 'D4': 62, 'E4': 64, 'F#4': 66, 'G4': 67, 'A4': 69, 'B4': 71,
        'C5': 72, 'D5': 74, 'E5': 76, 'F#5': 78, 'G5': 79, 'A5': 81, 'B5': 83, 'D6': 86, 'G6': 91}
hz = lambda m: 440 * 2 ** ((m - 69) / 12)
def add(sig, t, pan=0.0, gain=1.0):
    i = int(t * SR); j = min(N, i + len(sig))
    if i >= N or j <= i: return
    s = sig[: j - i] * gain
    L[i:j] += s * np.sqrt((1 - pan) / 2) * 1.414; R[i:j] += s * np.sqrt((1 + pan) / 2) * 1.414
def musicbox(f, dur=1.6, amp=0.22):
    n = int(SR * dur); t = np.arange(n) / SR
    env = np.exp(-t * 3.2) * np.minimum(1, t / 0.003)
    s = (np.sin(2 * np.pi * f * t) + 0.45 * np.sin(2 * np.pi * f * 2.01 * t) * np.exp(-t * 6)
         + 0.25 * np.sin(2 * np.pi * f * 3.98 * t) * np.exp(-t * 11) + 0.12 * np.sin(2 * np.pi * f * 6.3 * t) * np.exp(-t * 20))
    return s * env * amp
def bass(f, dur, amp=0.18):
    n = int(SR * dur); t = np.arange(n) / SR
    env = np.exp(-t * 2.5) * np.minimum(1, t / 0.01)
    return (np.sin(2 * np.pi * f * t) + 0.3 * np.sin(2 * np.pi * 2 * f * t)) * env * amp
def jingle(amp=0.05, dur=0.12):
    n = int(SR * dur); t = np.arange(n) / SR
    x = rng.standard_normal(n); x = np.diff(np.concatenate([[0], x]))  # brighten
    ring = sum(np.sin(2 * np.pi * f * t + rng.uniform(0, 6)) for f in rng.uniform(5200, 9000, 5)) * 0.25
    return (x * 0.5 + ring) * np.exp(-t * 38) * amp
# melody: (note, beats)
A1 = [('B4', 1), ('B4', 1), ('B4', 2), ('B4', 1), ('B4', 1), ('B4', 2), ('B4', 1), ('D5', 1), ('G4', 1.5), ('A4', .5), ('B4', 4)]
B1 = [('C5', 1), ('C5', 1), ('C5', 1.5), ('C5', .5), ('C5', 1), ('B4', 1), ('B4', 1), ('B4', .5), ('B4', .5),
      ('B4', 1), ('A4', 1), ('A4', 1), ('B4', 1), ('A4', 2), ('D5', 2)]
B2 = [('C5', 1), ('C5', 1), ('C5', 1.5), ('C5', .5), ('C5', 1), ('B4', 1), ('B4', 1), ('B4', .5), ('B4', .5),
      ('D5', 1), ('D5', 1), ('C5', 1), ('A4', 1), ('G4', 4)]
mel = A1 + B1 + A1 + B2
t = 0.0
for nm, b in mel:
    f = hz(NOTE[nm]); add(musicbox(f, 1.8 if b < 4 else 3.0), t, pan=-0.1)
    add(musicbox(f * 2, 0.9, 0.05), t + 0.004, pan=0.3)  # sparkly octave
    t += b * Q
# chords per bar: root notes for bass + chord tones for soft offbeat plinks
CH = ['G', 'G', 'G', 'G', 'C', 'G', 'A', 'D', 'G', 'G', 'G', 'G', 'C', 'G', 'D', 'G']
ROOT = {'G': 'G3', 'C': 'C4', 'A': 'A3', 'D': 'D4'}
TONES = {'G': ['G4', 'B4', 'D5'], 'C': ['C5', 'E5', 'G5'], 'A': ['A4', 'C5', 'E5'], 'D': ['D5', 'F#5', 'A5']}
for bar, c in enumerate(CH):
    t0 = bar * 4 * Q; r = hz(NOTE[ROOT[c]]) / 2
    add(bass(r, 2 * Q), t0, pan=0.0); add(bass(r * 1.5 if c != 'A' else r * 1.5, 2 * Q, 0.13), t0 + 2 * Q)
    if bar < 15:
        for k, beat in enumerate([1, 3]):
            add(musicbox(hz(NOTE[TONES[c][k % 3 + 1]]), 0.8, 0.06), t0 + beat * Q, pan=0.35)
# sleigh bells: eighth notes, accent on beats, out for the final held note
for k in range(int(60 * 2)):
    tt = k * Q / 2
    if tt > 27.4: break
    add(jingle(0.07 if k % 2 == 0 else 0.04), tt, pan=0.5 if k % 2 else -0.5)
# --- sound effects -------------------------------------------------------
def noise_sweep(dur, f0, f1, amp):
    n = int(SR * dur); t = np.arange(n) / SR; x = rng.standard_normal(n)
    fc = f0 * (f1 / f0) ** (t / dur); out = np.zeros(n); y = 0.0; a = 0.0
    for i in range(n):  # one-pole low-pass with moving cutoff
        a = 1 - np.exp(-2 * np.pi * fc[i] / SR); y += a * (x[i] - y); out[i] = y
    env = np.sin(np.pi * np.clip(t / dur, 0, 1)) ** 1.5
    return out * env * amp
add(noise_sweep(1.8, 300, 4500, 0.35), 0.15, pan=-0.3)          # takeoff whoosh
add(noise_sweep(1.4, 500, 3000, 0.22), 4.0, pan=0.3)            # climb whoosh
for k in range(60):                                              # magic sparkle while 2027 is traced
    tt = 7 + rng.uniform(0, 11); nm = rng.choice(['G5', 'B5', 'D6', 'A5', 'E5', 'G6'])
    add(musicbox(hz(NOTE[nm]), 0.7, 0.05), tt, pan=rng.uniform(-0.8, 0.8))
n = int(SR * 1.6); tt = np.arange(n) / SR                         # dizzy wobble: a soft slide whistle down
f = 1400 * (0.45 ** (tt / 1.6)) * (1 + 0.06 * np.sin(2 * np.pi * 7 * tt))
add(np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt * 1.2) * 0.07, 18.2, pan=0.2)
for k, nm in enumerate(['G5', 'B5', 'D6', 'G6']):                # "Ho ho ho" bell flourish
    add(musicbox(hz(NOTE[nm]), 1.2, 0.08), 23.0 + k * 0.09, pan=-0.4 + k * 0.25)
for k, nm in enumerate(['D5', 'G5', 'B5', 'D6', 'G6']):          # greeting chime as the title appears
    add(musicbox(hz(NOTE[nm]), 2.6, 0.09), 25.1 + k * 0.07, pan=-0.5 + k * 0.25)
# Santa's voice: "Ho, ho, ho!" as the speech bubble appears (23.4 s); music ducks under it
import os
VOICE = os.environ.get('VOICE', 'hoho48.wav'); VT = float(os.environ.get('VOICE_T', '23.35'))
if os.path.exists(VOICE):
    with wave.open(VOICE) as w:
        v = np.frombuffer(w.readframes(w.getnframes()), '<i2').astype(np.float64) / 32767
        if w.getnchannels() == 2: v = v.reshape(-1, 2).mean(1)
    i0 = int(VT * SR); i1 = min(N, i0 + len(v)); duck = np.ones(N)
    ramp = int(0.15 * SR); duck[max(0, i0 - ramp):i0] = np.linspace(1, 0.45, min(ramp, i0)); duck[i0:i1] = 0.45
    duck[i1:min(N, i1 + ramp)] = np.linspace(0.45, 1, min(ramp, N - i1)); L *= duck; R *= duck
    pk = max(np.max(np.abs(L)), np.max(np.abs(R)))
    L[i0:i1] += v[: i1 - i0] * pk * 0.9; R[i0:i1] += v[: i1 - i0] * pk * 0.9
    print('voice mixed at', VT)
# --- master ---------------------------------------------------------------
mix = np.stack([L, R], 1)
t = np.arange(N) / SR
mix *= np.minimum(1, t / 0.05)[:, None] * np.clip((DUR - t) / 0.9, 0, 1)[:, None]  # 0.9 s fade at the end
pk = np.max(np.abs(mix)); mix = np.tanh(mix / pk * 1.15) * 0.85
pcm = (mix * 32767).astype('<i2')
with wave.open(sys.argv[1], 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
print('wrote', sys.argv[1], f'{DUR}s', f'tempo {BPM:.1f} bpm')
