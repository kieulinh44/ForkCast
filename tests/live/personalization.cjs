const {test,expect}=require('@playwright/test');
const headers={'X-ForkCast-Request':'1'};
test.afterEach(async({page})=>{const s=await(await page.request.get('/api/state')).json();await page.request.delete('/api/state',{headers,data:{revision:s.revision}});});
test('real canonical manual and menu-linked reviews preserve provenance, edits and guest isolation',async({page,browser,baseURL})=>{
 await page.request.get('/api/state');
 const versions=async()=>{const p=await(await page.request.get('/api/personalization')).json();return {state_revision:p.state_revision,personalization_revision:p.personalization_revision};};
 const mutate=async(method,path,fields)=>{const r=await page.request[method](path,{headers,data:{...await versions(),...fields}});expect(r.ok(),await r.text()).toBe(true);return r.json();};
 let result=await mutate('post','/api/feedback',{dish:'Manual soup',restaurant_name:'Manual cafe',rating:4,notes:'Loved lime'});
 const manual=result.personalization.reviews[0];expect(manual.origin).toBe('manual');expect(Number.isSafeInteger(manual.created_at)).toBe(true);
 const workflow=await(await page.request.get('/api/menu')).json();
 const saved=await(await page.request.put('/api/menu',{headers,data:{state_revision:result.revision,menu_revision:workflow.menu_revision,menu:{restaurant_name:'First sample diner',currency:'USD',items:[{name:'Lime lentils',price:12,description:'Lime and herbs'}]}}})).json();
 result=await mutate('post','/api/feedback',{dish:'Lime lentils',restaurant_name:'First sample diner',item_id:saved.menu.items[0].id,menu_revision:saved.menu_revision,rating:5,notes:'Loved lime and herbs'});
 const linked=result.personalization.reviews.find(x=>x.origin==='menu');expect(linked.menu_snapshot.price).toBe(12);expect(linked.restaurant_name).toBe('First sample diner');
 await mutate('patch',`/api/feedback/${manual.id}`,{dish:'Manual soup',restaurant_name:'Manual cafe',rating:3,notes:'I prefer less sweetness'});
 const current=await(await page.request.get('/api/menu')).json();const state=await(await page.request.get('/api/state')).json();
 expect((await page.request.put('/api/menu',{headers,data:{menu_revision:current.menu_revision,state_revision:state.revision,manual_replacement:true,menu:{restaurant_name:'Second sample diner',items:[{name:'Other soup'}]}}})).ok()).toBe(true);
 const persisted=await(await page.request.get('/api/personalization')).json();expect(persisted.reviews.find(x=>x.id===linked.id).menu_snapshot.restaurant_name).toBe('First sample diner');
 const other=await browser.newContext({baseURL});try{await other.request.get('/api/state');expect((await(await other.request.get('/api/personalization')).json()).reviews).toEqual([]);}finally{const s=await(await other.request.get('/api/state')).json();await other.request.delete('/api/state',{headers,data:{revision:s.revision}});await other.close();}
 await mutate('delete',`/api/feedback/${manual.id}`,{});result=await mutate('delete','/api/feedback',{});expect(result.personalization.reviews).toEqual([]);expect(result.state.feedback).toEqual([]);
});
