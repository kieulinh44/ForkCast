const {test,expect}=require('@playwright/test');
const fs=require('node:fs/promises');const path=require('node:path');
test('I ordered this opens an authoritative linked review without saving or calling AI',async({page})=>{
 const writes=[];
 const item={id:'dish-1',name:'Smoky soup',description:'Tomato and herbs',price:12,price_note:''};
 const state={profile:{},mood:'',craving:'',feedback:[],menuUrl:''};
 await page.route('http://forkcast.test/**',async route=>{
  const request=route.request(),p=new URL(request.url()).pathname;
  if(p.startsWith('/api/')&&request.method()!=='GET')writes.push(p);
  const data={
   '/api/health':{ok:true,database:{ok:true,schema_version:4},features:{preference_learning:true},services:{}},
   '/api/state':{state,revision:0},
   '/api/personalization':{state_revision:0,personalization_revision:0,reviews:[],preferences:[]},
   '/api/menu/import-jobs/active':{job:null},
   '/api/menu':{menu_revision:7,state_revision:0,context_changed:false,menu:{restaurant_name:'Synthetic diner',currency:'USD',source:'manual',reviewed:true,warnings:[],items:[item]},recommendations:{items:[{item_id:item.id,name:item.name,description:item.description,price:item.price,currency:'USD',reason:'Menu match',evidence:item.name,budget_status:'not_set',cautions:['Confirm details with staff']}],message:'',warnings:[],excluded:[]}}
  };
  if(p in data)return route.fulfill({json:data[p]});
  if(p.startsWith('/api/'))return route.fulfill({status:404,json:{}});
  try{return route.fulfill({body:await fs.readFile(path.join(__dirname,'..',p==='/'?'index.html':p)),contentType:p.endsWith('.js')?'text/javascript':p.endsWith('.css')?'text/css':p.endsWith('.svg')?'image/svg+xml':'text/html'});}catch{return route.fulfill({status:404,body:''});}
 });
 await page.goto('http://forkcast.test/#picks');
 await expect.poll(()=>page.evaluate(()=>window.ForkCastPersonalization.enabled)).toBe(true);
 await page.getByRole('button',{name:'I ordered this',exact:true}).click();
 await expect(page).toHaveURL(/#feedback$/);
 await expect(page.getByLabel('Dish name',{exact:true})).toHaveValue('Smoky soup');
 await expect(page.getByLabel('Dish name',{exact:true})).toHaveAttribute('readonly','');
 await expect(page.locator('#feedback-form').getByLabel('Restaurant name',{exact:true})).toHaveValue('Synthetic diner');
 expect(writes).toEqual([]);
});
