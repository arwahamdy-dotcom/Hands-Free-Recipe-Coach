"""Recipe Coach 78. One instance per camera worker, one history per ByteTrack ID."""
from collections import Counter, deque
from pathlib import Path
import hashlib
import ingredient_focus as focus
import cv2

WEIGHTS = Path(__file__).resolve().parent / "models" / "ingredients.pt"
SHA = "b460e195901f67082a33f3002867ecbbe048eb12e4df7fe14f64434ec7cb7c64"
ALIASES = {"tomatoes":"tomato", "potatoes":"potato", "sweet potatoes":"sweet potato",
           "pepper":"bell pepper","peppers":"bell pepper","oil":"cooking oil",
           "fava beans":"broad beans","spring onion":"green onion","scallions":"green onion",
           "ground meat":"minced meat","yoghurt":"yogurt","chilli powder":"chili powder",
           "chilli pepper":"chili pepper","red lentil":"red lentils","chickpea":"chickpeas",
           "garlic cloves":"garlic","semna":"ghee","aubergine":"eggplant","courgette":"zucchini",
           "strawberries":"strawberry","green bean":"green beans","shrimps":"shrimp"}

class IngredientTracker:
    def __init__(self):
        self.model = None
        self.names = set()
        self.backend = 'YOLO unavailable · manual check'
        self.reset()
        try:
            import torch
            from ultralytics import YOLO
            if hashlib.sha256(WEIGHTS.read_bytes()).hexdigest() != SHA:
                raise ValueError("Expected the original Recipe Coach checkpoint")
            self.device = "cuda:0" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
            net = YOLO(str(WEIGHTS))
            self.names = set(net.names.values())
            if len(self.names) != 78:
                raise ValueError("Expected 78 ingredient classes")
            from ultralytics.trackers.byte_tracker import BYTETracker
            from ultralytics.utils import YAML, IterableSimpleNamespace
            from ultralytics.utils.checks import check_yaml
            self.tracker = BYTETracker(IterableSimpleNamespace(**YAML.load(check_yaml("bytetrack.yaml"))))
            self.model = net
            self.backend = 'YOLO26s · ByteTrack'
            print('[ingredients]', self.backend, self.device, flush=True)
        except Exception as exc:
            print('[ingredients] manual check only:', exc, flush=True)

    def reset(self):
        self.history = {}
        self.memory = {}
        self.visible = []
        self.t = 0
        self.samples = {}
        self.focus = False
        self.until = 0
        if hasattr(self,'tracker'):
            self.tracker.reset()

    def resolve(self, name):
        key = ' '.join(name.lower().replace('-', ' ').split())
        if key in self.names:
            return key
        key = ALIASES.get(key, key)
        for candidate in (key, key.rstrip('s') if key.endswith('s') else key+'s'):
            if candidate in self.names:
                return candidate
        return None

    def scan(self, frame, now, hand=None):
        if self.model is None:
            return
        try:
            rows,sources = focus.detect(self,frame,hand)
            self.update(rows,now)
            focus.cache(self,frame,sources,now)
        except Exception as exc:
            print('[ingredients] tracking stopped:', exc, flush=True)
            self.model = None
            self.reset()
            self.backend = 'YOLO unavailable · manual check'

    def update(self, rows, now):
        self.t += 1
        self.visible = []
        self.history = {i:s for i,s in self.history.items() if self.t-s[0]<=7}
        self.memory = {k:v for k,v in self.memory.items() if now-v[1]<=4}
        current = {}
        for i, raw, score, box in rows:
            last,n,h = self.history.get(i,(-1,0,deque(maxlen=5)))
            n = n+1 if last == self.t-1 else 1
            h.append((raw,score))
            self.history[i] = self.t,n,h
            if n < 3:
                continue
            totals = Counter()
            for name, conf in h:
                totals[name] += conf
            vote = max((name for name,_ in reversed(h)),key=totals.get)
            # Never attach another class's confidence to the voted name.
            conf = next(v for label,v in reversed(h) if label==vote)
            self.visible.append(dict(id=i,label=vote,raw=raw,conf=round(conf,3),box=box))
            current[vote] = max(conf,current.get(vote,0))
        self.memory.update({k:(v,now) for k,v in current.items()})

    def statuses(self,wanted):
        out = {}
        for name in wanted:
            cls = self.resolve(name)
            if self.model is None or not cls:
                out[name] = dict(status='unsure', conf=0, why='Manual confirmation needed')
            elif cls not in self.memory:
                out[name] = dict(status='absent',conf=0)
            else:
                conf,_ = self.memory[cls]
                out[name] = dict(status='detected' if conf>=.60 else 'unsure',conf=round(conf,2))
        return out

    def draw(self,frame):
        h,w = frame.shape[:2]
        scale = max(.48,w/1250)
        for item in self.visible:
            x,y,r,b = [int(v*k) for v,k in zip(item['box'],(w,h,w,h))]
            color = (90,235,130) if item['conf']>=.60 else (40,185,255)
            cv2.rectangle(frame,(x,y),(r,b),color,max(2,int(scale*3)))
            suffix = f"{item['conf']:.0%}" if item['label']==item['raw'] else "voted"
            title = f"{item['label']} #{item['id']}  {suffix}"
            tw,th = cv2.getTextSize(title,0,scale,2)[0]
            x = max(0,min(x,w-tw-12))
            y = max(th+12,y)
            cv2.rectangle(frame,(x,y-th-12),(x+tw+12,y), (20,38,35),-1)
            cv2.putText(frame,title,(x+5,y-6),0,scale,color,2,cv2.LINE_AA)
