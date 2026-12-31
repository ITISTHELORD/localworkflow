// Check the inline script against a minimal, offline DOM. Never sends a request.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const html = fs.readFileSync(path.join(__dirname, '../docs/demo.html'), 'utf8');
const data = html.match(/<script type="application\/json" id="recording">(.+?)<\/script>/)[1];
const {rows} = JSON.parse(data);
const js = html.match(/<script>([\s\S]+?)<\/script>/)[1];
const controls = new Map();
for (const [,id] of html.matchAll(/ id="([a-zA-Z]+)"/g)) {
    assert(!controls.has(id), 'Duplicate control');
    controls.set(id, {style:{},checked:true, options:[], add(item){this.options.push(item)},
        handlers:{}, addEventListener(event, handler){this.handlers[event]=handler}});
}
const get = id=>controls.get(id);
get('recording').textContent = data;
get('samples').value = '0';
const document = {getElementById:get};
function Option(text,value){this.text=text; this.value=value;}
vm.runInNewContext(js, {document,Option}, {timeout:3000});
assert.equal(get('samples').options.length,8);
const read = id=>Number(String(get(id).textContent).replaceAll(',',''));
for(const [i,row] of rows.entries()){
    get('samples').value=String(i);
    get('samples').handlers.change();
    const {raw,result,recall} = row.parts;
    assert.equal(get('raw').textContent, raw.text);
    assert.equal(get('result').textContent, result.text);
    assert.equal(read('before'), raw.tokens);
    assert.equal(read('after'), result.tokens);
    assert.equal(read('saved'), row.net);
    assert.equal(read('cost'), recall.tokens);
    assert.equal(get('retrieved').hidden,!recall.tokens);
    if(recall.tokens){
        get('include').value='none';
        get('include').handlers.change();
        assert.equal(read('cost'),0);
        assert.equal(read('saved'),row.net+recall.tokens);
        assert.equal(get('retrieved').hidden,true);
    }
    if(raw.text!==result.text){
        assert.equal(get('recallOption').hidden,false);
        assert.equal(get('line').disabled,!recall.tokens);
        get('include').value='all';
        get('include').handlers.change();
        assert.equal(read('cost'),raw.tokens);
        assert.equal(read('saved'),result.tokens);
        assert.equal(get('extra').textContent, raw.text);
        assert.equal(get('deltaLabel').textContent,'Extra tokens');
        assert.match(get('rate').textContent,/more tool text/);
    }else{
        assert.equal(get('recallOption').hidden,true);
        assert.equal(get('rate').textContent,'Same number of tokens');
    }
    if(row.exit_code)assert.equal(raw.text,result.text);
}
console.log('All 8 recorded examples, recovery switches and displayed totals passed.');
