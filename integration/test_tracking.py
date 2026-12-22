"""Exercise the live temporal filter without a webcam."""
from ingredient_tracker import IngredientTracker

def run():
    d=IngredientTracker.__new__(IngredientTracker)
    d.model=object()
    d.names={'tomato','egg','bell pepper','onion','chili powder','cooking oil','salt'}
    d.reset()
    box=[.1,.1,.5,.5]
    for i,label in enumerate(['tomato','onion','onion','tomato','onion']):
        d.update([(7,label,.95 if label=='tomato' else .25,box),(8,'tomato',.8,box)], i*.1)
        if i<2:
            assert not d.visible
        else:
            assert [row['id'] for row in d.visible]==[7,8]
            assert d.visible[0]['label']=='tomato'
    assert d.statuses(['Tomatoes'])['Tomatoes']['status']=='detected'
    assert d.statuses(['Parsley'])['Parsley']['status']=='unsure'
    assert d.resolve('Eggs')=='egg' and d.resolve('Oil')=='cooking oil'
    assert d.resolve('Peppers')=='bell pepper'
    d.update([],1)
    d.update([(7,'onion',.99,box)],1.1)
    assert not d.visible
    for t in range(2,11):d.update([],t)
    assert not d.history and not d.memory
    d.reset()
    assert d.t==0 and not d.visible
    print('Ingredient tracking checks passed')

if __name__=='__main__':
    run()
