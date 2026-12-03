"""A shifted wall clock for the date tests (tests/run_dated.py): every Python process started with this folder on
PYTHONPATH and DD_CLOCK_SHIFT=<seconds> in its environment sees «now» moved by that many seconds — the test, the
app code it imports and the computers in miniature it starts (tests/p2p_node.py inherits the environment), all on
one shared clock that keeps ticking.

Shifted: time.time / time_ns / localtime / gmtime / ctime / asctime / strftime (without a time tuple) and
datetime.date.today / datetime.datetime.now / today / utcnow. Not shifted: time.monotonic, perf_counter and sleep
(timeouts and waits stay real), SQLite's 'now', OpenSSL, a browser's Date. Without DD_CLOCK_SHIFT this file does
nothing.

As in freezegun, datetime.date and datetime.datetime become subclasses of the real ones (isinstance() of a real
date still holds), and sqlite3 gets adapters for them. The replacements of the time functions are staticmethods:
logging keeps `converter = time.localtime` as a class attribute, and a plain function there would be bound."""
import os

_SHIFT = os.environ.get("DD_CLOCK_SHIFT", "").strip()


def _install(shift: float):
    import datetime as _dt
    import sqlite3
    import time as _t

    real_time, real_time_ns = _t.time, _t.time_ns
    real_localtime, real_gmtime, real_strftime = _t.localtime, _t.gmtime, _t.strftime
    real_ctime, real_asctime = _t.ctime, _t.asctime
    shift_ns = int(shift * 1e9)

    def time():
        return real_time() + shift

    def time_ns():
        return real_time_ns() + shift_ns

    def localtime(secs=None):
        return real_localtime(time() if secs is None else secs)

    def gmtime(secs=None):
        return real_gmtime(time() if secs is None else secs)

    def strftime(fmt, t=None):
        return real_strftime(fmt, localtime() if t is None else t)

    def ctime(secs=None):
        return real_ctime(time() if secs is None else secs)

    def asctime(t=None):
        return real_asctime(localtime() if t is None else t)

    for f in (time, time_ns, localtime, gmtime, strftime, ctime, asctime):
        setattr(_t, f.__name__, staticmethod(f))

    real_date, real_datetime = _dt.date, _dt.datetime

    class _Meta(type):
        def __instancecheck__(cls, obj):
            return isinstance(obj, cls._real)

        def __subclasscheck__(cls, sub):
            return issubclass(sub, cls._real)

    class date(real_date, metaclass=_Meta):
        _real = real_date

        @classmethod
        def today(cls):
            return cls.fromtimestamp(time())

    class datetime(real_datetime, metaclass=_Meta):
        _real = real_datetime

        @classmethod
        def now(cls, tz=None):
            return cls.fromtimestamp(time(), tz)

        @classmethod
        def today(cls):
            return cls.fromtimestamp(time())

        @classmethod
        def utcnow(cls):
            return cls.fromtimestamp(time(), _dt.timezone.utc).replace(tzinfo=None)

    for c, real in ((date, real_date), (datetime, real_datetime)):
        c.__name__ = c.__qualname__ = real.__name__
        c.__module__ = "datetime"
    _dt.date, _dt.datetime = date, datetime
    # the same text as sqlite3's own adapters of date and datetime (Python 3.11)
    sqlite3.register_adapter(date, lambda v: v.isoformat())
    sqlite3.register_adapter(datetime, lambda v: v.isoformat(" "))
    _sqlite_now(sqlite3, time, real_gmtime, real_strftime)
    _file_times(shift, shift_ns)
    _ssl_dates()


def _file_times(shift, shift_ns):
    """Files are written on the shifted clock too: os.stat / os.lstat (and so Path.stat, os.path.getmtime) add the
    shift to the times, os.utime takes it away again. Otherwise a file written a second ago looks two months old to the
    program (the X-ray inbox, the offline copies keep files by their age)."""
    import os as _os

    real_stat, real_lstat, real_utime = _os.stat, _os.lstat, _os.utime
    keep = ("st_file_attributes", "st_reparse_tag", "st_blocks", "st_blksize", "st_rdev", "st_flags", "st_gen")

    def moved(st):
        extra = {f: getattr(st, f) for f in keep if hasattr(st, f)}
        for f in ("st_atime", "st_mtime", "st_ctime"):
            extra[f] = getattr(st, f) + shift
            extra[f + "_ns"] = getattr(st, f + "_ns") + shift_ns
        seq = list(st[:7]) + [int(extra["st_atime"]), int(extra["st_mtime"]), int(extra["st_ctime"])]
        return _os.stat_result(seq, extra)

    def stat(path, *, dir_fd=None, follow_symlinks=True):
        return moved(real_stat(path, dir_fd=dir_fd, follow_symlinks=follow_symlinks))

    def lstat(path, *, dir_fd=None):
        return moved(real_lstat(path, dir_fd=dir_fd))

    def utime(path, times=None, *, ns=None, dir_fd=None, follow_symlinks=True):
        if times is not None:
            times = (times[0] - shift, times[1] - shift)
        if ns is not None:
            ns = (ns[0] - shift_ns, ns[1] - shift_ns)
        k = {"dir_fd": dir_fd, "follow_symlinks": follow_symlinks}
        return real_utime(path, times, **k) if ns is None else real_utime(path, ns=ns, **k)

    _os.stat, _os.lstat, _os.utime = stat, lstat, utime


def _ssl_dates():
    """OpenSSL checks a certificate's dates against the real clock, which the shift cannot reach: a certificate the
    program made «today» on the shifted clock is not valid yet, or expired, for it. While the clock is shifted every
    SSLContext skips that one check (X509_V_FLAG_NO_CHECK_TIME); the chain, the names and the rest are checked as usual."""
    import ssl

    no_check_time = 0x200000
    real_new = ssl.SSLContext.__new__

    def __new__(cls, protocol=None, *a, **k):
        ctx = real_new(cls, protocol, *a, **k)
        ctx.verify_flags |= no_check_time
        return ctx

    ssl.SSLContext.__new__ = staticmethod(__new__)


def _sqlite_now(sqlite3, now, gmtime, strftime):
    """SQLite's own 'now' follows the shifted clock too: replica.py stamps row versions both in triggers
    (julianday('now')) and in Python (time.time()), and two clocks apart made a restored backup lose to an older edit.
    Every connection overloads date/time/datetime/julianday/strftime/unixepoch (SQLite lets a connection overload
    a built-in); an overload puts the shifted UTC time in place of 'now' and asks the real built-in on a private
    connection, so every modifier ('localtime', '+1 day', '%Y-%m') works as before."""
    import threading

    real_connect = sqlite3.connect
    side = real_connect(":memory:", check_same_thread=False)
    lock = threading.Lock()
    names = ("date", "time", "datetime", "julianday", "strftime", "unixepoch")
    fmt_first = {"strftime"}

    def stamp():
        t = now()
        return strftime("%Y-%m-%d %H:%M:%S", gmtime(t)) + f".{int(t * 1000) % 1000:03d}"  # UTC, as SQLite's own

    def make(name):
        def fn(*args):
            args = list(args)
            i = 1 if name in fmt_first else 0
            if len(args) == i:  # date() / unixepoch() with no time value: now
                args.append("now")
            if isinstance(args[i], str) and args[i].strip().lower() == "now":
                args[i] = stamp()
            with lock:
                return side.execute(f"SELECT {name}({', '.join('?' * len(args))})", args).fetchone()[0]
        return fn

    fns = {n: make(n) for n in names}

    def connect(*a, **k):
        con = real_connect(*a, **k)
        for n, fn in fns.items():
            for argc in range(0, 7):
                if n in fmt_first and argc == 0:
                    continue
                con.create_function(n, argc, fn)
        return con

    sqlite3.connect = connect
    sqlite3.dbapi2.connect = connect


if _SHIFT:
    _install(float(_SHIFT))
