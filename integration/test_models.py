"""Local smoke check for packaged model weights. No camera or registration."""
import numpy as np
from ingredient_tracker import IngredientTracker
from yolo_tracker import YoloObjectTracker, YoloPoseTracker
from face_id import SFaceEmbedder

if __name__ == '__main__':
    blank=np.zeros((360,640,3),dtype=np.uint8)
    detector=IngredientTracker()
    assert detector.model is not None and len(detector.names)==78
    detector.scan(blank, 0, (.25,.25,.5,.6))
    assert detector.model is not None and detector.focus
    assert not detector.visible
    print('78 classes, ByteTrack and hand crop loaded')
    assert not YoloObjectTracker().track(blank)
    assert not YoloPoseTracker().wrist(blank)
    print('Utensil and pose inference passed on blank frame')
    assert not SFaceEmbedder().faces(blank)
    print('Face models loaded, no face on blank frame')
