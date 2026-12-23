const fs=require("fs"),assert=require("assert");
const js=fs.readFileSync(require("path").join(__dirname,"../web/show.js"),"utf8");
const trans=[],calls=[],ui={message:{value:"请检查"},target:{value:"mind"},send:{},chatStatus:{},messages:{}};
const id=k=>ui[k], refresh=()=>{},drawChat=()=>{},signedIn=()=>true, setTimeout=fn=>fn();
let transient=trans,epoch=1,sending=false,recent=[];
async function request(url,body){calls.push(body);return calls.length<4?{ticket:91}:{answer:"已完成"}}
eval(js.slice(js.indexOf("async function sendMessage"),js.indexOf("id('openChat').onclick"))+";sendMessage().then(()=>{assert.equal(transient[0].reply,'已完成');assert.equal(transient[0].pending,false);assert.equal(calls.filter(x=>x.op=='chat').length,1);assert.equal(calls.filter(x=>x.op=='result').length,3);console.log('web wait OK')})")
