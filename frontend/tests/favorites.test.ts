import test from "node:test";
import assert from "node:assert/strict";
import {FAVORITES_KEY,readFavorites,toggleFavorite} from "../lib/favorites.ts";
function memory(initial:string|null=null) {
  let value=initial;
  return {getItem:(_key:string)=>value,setItem:(_key:string,next:string)=>{value=next;}};
}
test("saved IDs survive a new read and can be removed",()=>{
  const store=memory();
  assert.deepEqual(toggleFavorite(store,"001_SYSU_1697").ids,["001_SYSU_1697"]);
  assert.deepEqual(readFavorites(store).ids,["001_SYSU_1697"]);
  assert.deepEqual(toggleFavorite(store,"001_SYSU_1697").ids,[]);
});
test("a second writer retains IDs saved by the first writer",()=>{
  const store=memory(); toggleFavorite(store,"one");toggleFavorite(store,"two");
  assert.deepEqual(readFavorites(store).ids,["one","two"]);
});
test("corrupted or unsupported saved data is not silently overwritten",()=>{
  for(const raw of ['broken','{"version":2,"ids":[]}','{"version":1,"ids":["../private"]}']){
    const store=memory(raw);
    assert.ok(readFavorites(store).error);
    assert.ok(toggleFavorite(store,"one").error);
    assert.equal(store.getItem(FAVORITES_KEY),raw);
  }
});
test("quota or denied access does not report a successful save",()=>{
  const store={getItem:()=>null,setItem:()=>{throw new Error("quota");}};
  assert.ok(toggleFavorite(store,"one").error);
  assert.deepEqual(toggleFavorite(store,"one").ids,[]);
  assert.ok(readFavorites({getItem:()=>{throw Error("denied");},setItem:()=>{}}).error);
});
