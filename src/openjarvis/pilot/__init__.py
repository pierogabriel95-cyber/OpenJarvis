"""Pilot: the assistant uses the mouse and keyboard, under a strict policy.

Ideas and parts of the Windows driver come from Open Ultron
(https://github.com/codeWithNitish01/OpenUltron, Copyright 2026 Nitish,
Apache-2.0). Pilot only runs in the user's own desktop session, started there;
the API server does not expose it, so a remote request cannot drive the PC.
"""
