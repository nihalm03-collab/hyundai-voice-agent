#!/usr/bin/env python3
"""
Diagnostic: Test ByteVector behavior in the actual pjsua2 SWIG bindings.
Run inside the Docker container:
    docker compose exec voice-demo python /app/tests/test_bytevector.py
OR copy into the container and run directly.
"""
import sys
import struct

try:
    import pjsua2 as pj
except ImportError:
    print("ERROR: pjsua2 not available. Run inside the Docker container.")
    sys.exit(1)

print(f"pjsua2 module: {pj.__file__}")
print(f"Python: {sys.version}")
print()

# ── Test 1: ByteVector construction ──────────────────────────────────────────
print("=" * 60)
print("TEST 1: ByteVector construction")
print("=" * 60)

# Empty
bv_empty = pj.ByteVector()
print(f"  ByteVector()             → len={len(bv_empty)}")

# From integer (allocate N zeros)
try:
    bv_int = pj.ByteVector(320)
    print(f"  ByteVector(320)          → len={len(bv_int)}")
except Exception as e:
    print(f"  ByteVector(320)          → ERROR: {e}")

# From bytes
try:
    bv_bytes = pj.ByteVector(b'\x01\x02\x03\x04')
    print(f"  ByteVector(bytes)        → len={len(bv_bytes)}, values={[bv_bytes[i] for i in range(len(bv_bytes))]}")
except Exception as e:
    print(f"  ByteVector(bytes)        → ERROR: {e}")

# From list of ints
try:
    bv_list = pj.ByteVector([1, 2, 3, 4])
    print(f"  ByteVector([1,2,3,4])    → len={len(bv_list)}, values={[bv_list[i] for i in range(len(bv_list))]}")
except Exception as e:
    print(f"  ByteVector([1,2,3,4])    → ERROR: {e}")

print()

# ── Test 2: ByteVector mutating methods ──────────────────────────────────────
print("=" * 60)
print("TEST 2: ByteVector mutating methods")
print("=" * 60)

bv = pj.ByteVector()
print(f"  Start: len={len(bv)}")

# push_back
try:
    bv.push_back(42)
    print(f"  After push_back(42): len={len(bv)}, [0]={bv[0]}")
except Exception as e:
    print(f"  push_back(42): ERROR: {e}")

# resize
try:
    bv.resize(320)
    print(f"  After resize(320): len={len(bv)}")
except Exception as e:
    print(f"  resize(320): ERROR: {e}")

# assign
try:
    bv.assign(320, 0)
    print(f"  After assign(320, 0): len={len(bv)}")
except Exception as e:
    print(f"  assign(320, 0): ERROR: {e}")

# Slice assignment
try:
    bv2 = pj.ByteVector()
    bv2.resize(10)
    bv2[0:5] = [10, 20, 30, 40, 50]
    print(f"  After slice assign: [{bv2[0]},{bv2[1]},{bv2[2]},{bv2[3]},{bv2[4]}]")
except Exception as e:
    print(f"  Slice assignment: ERROR: {e}")

# Direct element set
try:
    bv3 = pj.ByteVector()
    bv3.resize(5)
    for i in range(5):
        bv3[i] = i + 100
    print(f"  After element set: [{bv3[0]},{bv3[1]},{bv3[2]},{bv3[3]},{bv3[4]}]")
except Exception as e:
    print(f"  Element set: ERROR: {e}")

print()

# ── Test 3: MediaFrame ───────────────────────────────────────────────────────
print("=" * 60)
print("TEST 3: MediaFrame creation and buf manipulation")
print("=" * 60)

try:
    mf = pj.MediaFrame()
    print(f"  New MediaFrame: type={mf.type}, size={mf.size}, len(buf)={len(mf.buf)}")

    # Try assigning buf
    mf.buf = pj.ByteVector(320)
    print(f"  After buf=ByteVector(320): len(buf)={len(mf.buf)}")

    # Try buf.resize
    mf2 = pj.MediaFrame()
    mf2.buf.resize(320)
    print(f"  After buf.resize(320): len(buf)={len(mf2.buf)}")

    # Try buf.assign
    mf3 = pj.MediaFrame()
    mf3.buf.assign(320, 0)
    print(f"  After buf.assign(320,0): len(buf)={len(mf3.buf)}")

    # *** Critical test: does buf getter return same object? ***
    mf4 = pj.MediaFrame()
    buf_ref1 = mf4.buf
    buf_ref2 = mf4.buf
    print(f"  buf is buf (same ref?): {buf_ref1 is buf_ref2}")

    # Modify via reference
    buf_ref1.resize(100)
    print(f"  Resize via ref1, check via ref2: len(ref1)={len(buf_ref1)}, len(ref2)={len(buf_ref2)}, len(mf4.buf)={len(mf4.buf)}")

except Exception as e:
    print(f"  MediaFrame test: ERROR: {e}")
    import traceback
    traceback.print_exc()

print()

# ── Test 4: Construct ByteVector from PCM audio bytes ────────────────────────
print("=" * 60)
print("TEST 4: ByteVector from actual PCM audio data")
print("=" * 60)

# Generate a 400 Hz sine wave, 20ms, 8kHz, PCM16
import math
SAMPLES = 160  # 20ms at 8kHz
freq = 400
pcm_samples = []
for i in range(SAMPLES):
    val = int(32000 * math.sin(2 * math.pi * freq * i / 8000))
    pcm_samples.append(val)
pcm_bytes = struct.pack(f'<{SAMPLES}h', *pcm_samples)
print(f"  Generated sine: {len(pcm_bytes)} bytes, first 6 bytes: {pcm_bytes[:6].hex()}")

# Method A: ByteVector() + assign from iterable
try:
    bv_a = pj.ByteVector()
    # signed char interpretation of each byte
    for b in pcm_bytes:
        sb = b if b < 128 else b - 256  # unsigned to signed
        bv_a.push_back(sb)
    print(f"  Method A (push_back loop): len={len(bv_a)}, first 6 = {[bv_a[i] for i in range(6)]}")
except Exception as e:
    print(f"  Method A: ERROR: {e}")

# Method B: ByteVector(list)
try:
    signed_list = [b if b < 128 else b - 256 for b in pcm_bytes]
    bv_b = pj.ByteVector(signed_list)
    print(f"  Method B (from list): len={len(bv_b)}")
except Exception as e:
    print(f"  Method B: ERROR: {e}")

# Method C: ByteVector(bytes)
try:
    bv_c = pj.ByteVector(pcm_bytes)
    print(f"  Method C (from bytes): len={len(bv_c)}")
except Exception as e:
    print(f"  Method C: ERROR: {e}")

# Method D: MediaFrame.buf = ByteVector (test if assignment persists)
try:
    mf = pj.MediaFrame()
    signed_list = [b if b < 128 else b - 256 for b in pcm_bytes]
    mf.buf = pj.ByteVector(signed_list)
    mf.size = len(pcm_bytes)
    mf.type = pj.PJMEDIA_FRAME_TYPE_AUDIO
    print(f"  Method D (MediaFrame.buf = ByteVector(list)): len(buf)={len(mf.buf)}, size={mf.size}, type={mf.type}")
except Exception as e:
    print(f"  Method D: ERROR: {e}")

print()

# ── Test 5: Enumerate all ByteVector methods ─────────────────────────────────
print("=" * 60)
print("TEST 5: Available ByteVector methods")
print("=" * 60)
bv_methods = [m for m in dir(pj.ByteVector) if not m.startswith('_')]
print(f"  Methods: {bv_methods}")

print()

# ── Test 6: Check AudioMediaPort availability ────────────────────────────────
print("=" * 60)
print("TEST 6: AudioMediaPort availability")
print("=" * 60)
if hasattr(pj, 'AudioMediaPort'):
    print("  AudioMediaPort: AVAILABLE")
    amp_methods = [m for m in dir(pj.AudioMediaPort) if not m.startswith('_')]
    print(f"  Methods: {amp_methods}")
else:
    print("  AudioMediaPort: NOT AVAILABLE")
    # Check for alternatives
    for name in sorted(dir(pj)):
        if 'audio' in name.lower() or 'media' in name.lower():
            if not name.startswith('_'):
                print(f"    {name}")

print()
print("=" * 60)
print("DIAGNOSTICS COMPLETE")
print("=" * 60)
