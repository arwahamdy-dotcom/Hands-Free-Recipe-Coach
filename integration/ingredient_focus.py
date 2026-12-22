"""Use the existing camera, merge full and close views, and explain a frozen observation."""
import base64
import cv2
import numpy as np

def focus_box(frame, hand):
    h,w=frame.shape[:2]
    if not hand:
        return None
    x,y,r,b=hand
    # hand_box already includes a margin. Extend towards the fingertips.
    side=int(min(h,w,max(.48*min(h,w),2.1*(r-x)*w,2.1*(b-y)*h)))
    left=int(np.clip((x+r)*.5*w-side*.5,0,w-side))
    top=int(np.clip((y+b)*.5*h-side*.63,0,h-side))
    return left,top,left+side,top+side

def iou(a,b):
    w=max(0,min(a[2],b[2])-max(a[0],b[0]))
    h=max(0,min(a[3],b[3])-max(a[1],b[1]))
    area=lambda v:(v[2]-v[0])*(v[3]-v[1])
    return w*h/max(1,area(a)+area(b)-w*h)

def detect(det,frame,hand):
    from ultralytics.engine.results import Boxes
    h,w=frame.shape[:2]
    crop=focus_box(frame,hand)
    if crop:
        det.last_crop=crop
        det.until=det.t+5
    elif det.t<det.until:
        crop=det.last_crop
    det.focus=bool(crop)
    views=[(0,0,w,h)]+([crop] if crop else [])
    candidates=[]
    for x,y,r,b in views:
        img=frame[y:b,x:r]
        result=det.model.predict(img,device=det.device,imgsz=640,conf=.10,
                                 max_det=80,verbose=False,rect=False)[0]
        for row in result.boxes.data.cpu().tolist():
            a,c,u,v,score,cls=row
            if (x,y,r,b)!=views[0] and (score<.25 or min(a,c,r-x-u,b-y-v)<2):
                continue
            candidates.append(([a+x,c+y,u+x,v+y,score,cls],(x,y,r,b),row))
    kept=[]
    for entry in sorted(candidates,key=lambda k:-k[0][4]):
        if not any(entry[1]!=other[1] and iou(entry[0],other[0])>.45 for other in kept):
            kept.append(entry)
    boxes=Boxes(np.array([k[0] for k in kept],dtype=np.float32).reshape(-1,6),(h,w))
    rows=[];sources={}
    for a,b,r,s,tid,score,cls,idx in det.tracker.update(boxes,frame):
        name=det.model.names[int(cls)]
        rows.append((int(tid),name,float(score),[float(a/w),float(b/h),float(r/w),float(s/h)]))
        sources[int(tid)]=kept[int(idx)]
    return rows,sources

def cache(det,frame,sources,now):
    det.samples={k:v for k,v in det.samples.items() if now-v[0]<6}
    for obj in det.visible[:6]:
        if obj['raw']!=obj['label']:continue
        _,(x,y,r,b),raw=sources[obj['id']]
        det.samples[obj['id']]=(now,frame[y:b,x:r].copy(),raw,obj['label'])
    if len(det.samples)>8:
        det.samples=dict(sorted(det.samples.items(),key=lambda p:p[1][0])[-8:])

def explain(det,tid):
    import time
    sample=det.samples.get(tid)
    if not sample or time.time()-sample[0]>6:
        return {'error':'Show the item again and choose Explain.'}
    _,img,target,label=sample
    h,w=img.shape[:2]
    x,y,r,b=map(int,target[:4])
    if min(r-x,b-y)<9:return {'error':'Please bring the item closer.'}
    settings=dict(device=det.device,imgsz=640,conf=.01,max_det=80,verbose=False,rect=False)
    def matched(result):
        return max((row[4] for row in result.boxes.data.cpu().tolist()
                    if row[5]==target[5] and iou(row,target)>=.5),default=0.)
    features=[]
    def capture(module,inputs):
        features.append(inputs[0][0][0].detach().float().cpu().numpy().copy())
    handle=det.model.predictor.model.model.model[-1].register_forward_pre_hook(capture)
    try:
        base=matched(det.model.predict(img,**settings)[0])
    finally:
        handle.remove()
    if not base:return {'error':'Could not reproduce this detection. Try again.'}
    feat=features[-1]
    arr=feat.reshape(feat.shape[0],-1).T.copy()
    avg,axis=cv2.PCACompute(arr,mean=None,maxComponents=1)
    projection=((arr-avg)@axis.T).reshape(feat.shape[1:])
    if projection.min() < -projection.max():projection=-projection
    # Map the square letterboxed input back to the original coordinates.
    side=max(h,w);offx=(side-w)//2;offy=(side-h)//2
    cam=cv2.resize(projection,(side,side))[offy+y:offy+b,offx+x:offx+r]
    cam=cv2.normalize(cam,None,0,255,cv2.NORM_MINMAX).astype('uint8')
    scores=[]
    for j in range(3):
        masked=[]
        for i in range(3):
            copy=img.copy()
            copy[y+(b-y)*j//3:y+(b-y)*(j+1)//3,x+(r-x)*i//3:x+(r-x)*(i+1)//3]=127
            masked.append(copy)
        scores.extend(matched(o) for o in det.model.predict(masked,**settings))
    # Send only the selected object's cropped thumbnail. No files or camera uploads.
    for size in (144,112,80):
        patch=cv2.resize(img[y:b,x:r],(size,size))
        heat=cv2.applyColorMap(cv2.resize(cam,(size,size)),cv2.COLORMAP_TURBO)
        pair=np.hstack((patch,cv2.addWeighted(patch,.48,heat,.52,0)))
        jpg=cv2.imencode('.jpg',pair,[cv2.IMWRITE_JPEG_QUALITY,55])[1]
        if jpg.size<4850:break
    return dict(id=tid,label=label,base=round(base,4),scores=[round(v,4) for v in scores],
                image=base64.b64encode(jpg).decode('ascii'))
