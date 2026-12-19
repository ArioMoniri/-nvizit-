"""Mascot video pipeline: cache key and file layout, the generated video index, the generator adapter
and QC. Build-time code only: a visit never needs a generator, the pod serves files.

Every line the mascot speaks is a signed text with its approved audio clip. A generator receives a
speaking plate and that clip, never text, and never anything from a patient's session.
"""
