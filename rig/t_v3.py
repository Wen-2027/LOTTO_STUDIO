import subprocess,sys,types
from lib import *
def old():
    """bundle.py exactly as in aa02f2c, inside today's package."""
    src=subprocess.check_output(["git","-C",WT,"show","aa02f2c:src/lotto_studio/data/bundle.py"]).decode(); m=types.ModuleType("lotto_studio.data.bundle_v3"); m.__package__="lotto_studio.data"; sys.modules[m.__name__]=m; exec(compile(src,"bundle_v3","exec"),m.__dict__); return m
def v3(): b=old().pack(members(),"0123456789"*4,M,stamp(-600)); assert b[:9]==b"LSBUNDLE\x03"; return b
