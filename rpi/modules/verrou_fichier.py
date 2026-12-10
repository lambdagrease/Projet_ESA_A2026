"""Verrou stable commun aux modifications et aux paiements T04."""
import os
from contextlib import contextmanager


@contextmanager
def verrou_exclusif(chemin):
    with open(chemin, "a+b") as flux:
        if os.name == "nt":
            import msvcrt
            if os.fstat(flux.fileno()).st_size == 0:
                flux.write(b"\0")
                flux.flush()
            flux.seek(0)
            msvcrt.locking(flux.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                flux.seek(0)
                msvcrt.locking(flux.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(flux.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(flux.fileno(), fcntl.LOCK_UN)
