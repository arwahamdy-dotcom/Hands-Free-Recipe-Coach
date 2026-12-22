"""Replay deterministic simulated landmarks against the two runtime settings."""
import ast
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root/'gestures'))
import test_engine as t

def replay():
    groups = {}
    for mode in ('regular','slow','brief pose loss','half','two loops','straight','three quarters'):
        hits = 0
        for seed in range(8):
            duration = [3.4,3.7,3.9,4.0][seed//2] if mode=='slow' else 1.6
            sweep = {'half':180,'two loops':720,'three quarters':250}.get(mode,370)
            tip = t.circle_tip(.9,.5,1.35,duration,1,sweep,seed*45,seed%2==0,aspect=.86)
            if mode=='straight':
                tip=t.polyline_tip([(.6,.5),(1.2,.5)],duration,1)
            gen=t.stroke_scenario(tip,tip(1),1,duration,duration+2,.001,seed)
            def sample(time):
                if mode=='brief pose loss' and 1.6<time<1.84:
                    return None
                return gen(time)
            events=t.run(t.engine(),sample,0,duration+2.5,fps=(15,30)[seed%2])
            hits+=t.fired(events).count('circle')
        groups[mode]=hits
    return groups

if __name__=='__main__':
    source=ast.parse((root/'integration/camera_worker.py').read_text(encoding='utf8'))
    settings=next(ast.literal_eval(a.value) for a in source.body if isinstance(a,ast.Assign) and getattr(a.targets[0],'id',None)=='TUNING')
    for key,val in settings.items(): setattr(t.cfg,key,val)
    new=replay()
    t.cfg.CIRCLE_POSE_GRACE=.15
    t.cfg.CIRCLE_SPEED_WINDOW=.15
    t.cfg.CIRCLE_MAX_TIME=3
    old=replay()
    for name in new: print(name,old[name],'=>',new[name],'/ 8')
    assert new['regular']==8 and new['slow']>old['slow'] and new['brief pose loss']>old['brief pose loss']
    assert not any(new[k] for k in ('half','two loops','straight','three quarters'))
