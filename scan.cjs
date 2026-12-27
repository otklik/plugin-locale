/* Parse sources as data. Never import or execute a plugin. */
const fs=require("fs"),path=require("path"),crypto=require("crypto")
const ts=require("./.local/ast/node_modules/typescript")
const html=require("./.local/ast/node_modules/parse5")
const root=fs.realpathSync(process.argv[2]),mode=process.argv[3]
const read=f=>fs.readFileSync(f,"utf8")
const inside=f=>fs.realpathSync(f).startsWith(root+path.sep)
const seen=new Set(), ranges=[],dicts=[],namespaces={},ids=new Map()
const literal=n=>!!n && (ts.isStringLiteral(n)||ts.isNoSubstitutionTemplateLiteral(n))
const fields=/^(?:title|placeholder|aria-label|ariaLabel|tooltip|emptyText|description|label|buttonText|helpText|alt|hint|textContent|innerText|children)$/
function add(file,a,b,v,type,role){
 if(typeof v!=="string"||!/[A-Za-z\u4e00-\u9fff]{2}/.test(v)||v.length>700||/^(?:https?:|data:|\/|[a-z]+:\/)|[<>]|\$\{|[\u0000-\u0008]/.test(v))return
 const rel=path.relative(root,file).split(path.sep).join("/")
 const id=rel+"|"+role+"|"+crypto.createHash('sha256').update(v).digest('hex').slice(0,14)
 ranges.push([rel,a,b,v,type,id])
}
function strings(obj){
 const result=Object.create(null)
 for(const x of obj.properties)if(ts.isPropertyAssignment(x)&&literal(x.initializer)&&x.name.text&&!["__proto__","prototype","constructor"].includes(x.name.text))result[x.name.text]=x.initializer.text
 return result
}
function parseJS(f,s,offset=0){
 const sf=ts.createSourceFile(f,s,ts.ScriptTarget.Latest,true,/\.tsx$/.test(f)?ts.ScriptKind.TSX:ts.ScriptKind.TS)
 if(sf.parseDiagnostics.length)return
 const rel=path.relative(root,f).split(path.sep).join("/")
 const inspect=(x,role)=>{if(literal(x))add(f,offset+x.getStart(sf),offset+x.end,x.text,"js",role)}
 function walk(n){
  if(ts.isVariableDeclaration(n)&&literal(n.initializer)&&/^(SYNC_NS|MARKET_NS|HISTORY_NS|RECOVERY_NS)$/.test(n.name.text))namespaces[n.name.text]=n.initializer.text
  if(ts.isVariableDeclaration(n)&&n.initializer&&literal(n.initializer)&&/^(LOCALE_NS|NS2?|I18N_NS|namespace)$/.test(n.name.text)){
   namespaces[n.name.text]??=n.initializer.text
  }
  if(ts.isObjectLiteralExpression(n)){
   const name=n.parent.name?.text
   if(/^(en|EN|ru|RU|UI_en|UI_ru|enUS|ruRU|en\$\d+)$/.test(name)){
    const map=strings(n)
    if(Object.keys(map).length>1){
     dicts.push([name,map])
     if(mode==="orca"&&/^(en|EN)$/.test(name)&&ts.isVariableDeclaration(n.parent)&&/i18n|locales?|lang|copy\.ts/i.test(rel))
       for(const x of n.properties)if(ts.isPropertyAssignment(x))inspect(x.initializer,"dict:"+x.name.text)
    }
   }
  }
  if(mode==="orca"){
   if(ts.isPropertyAssignment(n)&&n.name?.text==="en"&&rel.endsWith("i18n.ts")&&n.parent.parent.name?.text){
    if(literal(n.initializer))inspect(n.initializer,"dict:"+n.parent.parent.name.text)
    if(ts.isObjectLiteralExpression(n.initializer))for(const x of n.initializer.properties)inspect(x.initializer,"dict:"+n.parent.parent.name.text+"."+x.name.text)
   }
   if(ts.isJsxText(n)){
    const a=n.getFullStart(),t=s.slice(a,n.end),v=t.trim()
    if(v)add(f,offset+a+t.indexOf(v),offset+a+t.indexOf(v)+v.length,v,"jsx","text")
   }
   if(ts.isJsxAttribute(n)&&fields.test(n.name.text)&&literal(n.initializer))add(f,offset+n.initializer.getStart(sf),offset+n.initializer.end,n.initializer.text,"jsxattr",n.name.text)
   if(ts.isJsxExpression(n)&&!ts.isJsxAttribute(n.parent))inspect(n.expression,"text")
   if(ts.isPropertyAssignment(n)&&fields.test(n.name.text))inspect(n.initializer,n.name.text)
   if(ts.isBinaryExpression(n)&&n.operatorToken.kind===ts.SyntaxKind.EqualsToken&&ts.isPropertyAccessExpression(n.left)&&fields.test(n.left.name.text))inspect(n.right,n.left.name.text)
   if(ts.isCallExpression(n)){
    const name=n.expression.name?.text||n.expression.text
    if(name==="setAttribute"&&literal(n.arguments[0])&&fields.test(n.arguments[0].text))inspect(n.arguments[1],n.arguments[0].text)
    if(["h","el","createElement"].includes(name)&&literal(n.arguments[0])&&/^(button|label|option|span|h[1-6]|p|small|strong|div|a)$/.test(n.arguments[0].text))for(const arg of n.arguments.slice(2))inspect(arg,"text")
    if(["createTextNode","alert","confirm"].includes(name))inspect(n.arguments[0],name)
    if(literal(n.arguments[0])&&/^(button|label|option|span|h[1-6]|p|small|strong|div|a)$/.test(n.arguments[0].text))for(const x of n.arguments.slice(2))inspect(x,"text")
   }
  }
  ts.forEachChild(n,walk)
 }
 walk(sf)
}
function file(f){
 f=path.resolve(f)
 if(!fs.existsSync(f)||!inside(f)||seen.has(f)||!fs.statSync(f).isFile()||fs.statSync(f).size>9000000)return
 seen.add(f)
 const s=read(f)
 if(!/\.html?$/.test(f)){parseJS(f,s);return}
 const doc=html.parse(s,{sourceCodeLocationInfo:true})
 function visit(n){
  const pos=n.sourceCodeLocation,tag=n.tagName
  if(tag==='script'){
   let src=n.attrs.find(a=>a.name==='src')?.value
   if(src&&!/[:?]/.test(src))file(path.join(path.dirname(f),src))
   else if(!src&&pos?.endTag)parseJS(f,s.slice(pos.startTag.endOffset,pos.endTag.startOffset),pos.startTag.endOffset)
   return
  }
  if(["style","pre","code","textarea","svg","template"].includes(tag))return
  if(n.nodeName==="#text"&&pos&&n.value.trim()){
   const t=s.slice(pos.startOffset,pos.endOffset),v=t.trim(),a=pos.startOffset+t.indexOf(v)
   if(v===n.value.trim())add(f,a,a+v.length,v,"html","text")
  }
  for(const a of n.attrs||[])if(fields.test(a.name)&&pos?.attrs?.[a.name]){
    const p=pos.attrs[a.name],raw=s.slice(p.startOffset,p.endOffset)
    if(/^[-\w]+\s*=\s*["']/.test(raw))add(f,p.startOffset,p.endOffset,a.value,"attr",a.name)
  }
  for(const ch of n.childNodes||[])visit(ch)
 }
 visit(doc)
}
if(mode==="dsh"){
 const pkg=JSON.parse(read(path.join(root,"package.json")))
 let f=pkg.exports?.["./client"]
 if(f&&typeof f==="object")f=f.default||f.import
 if(typeof f==="string")file(path.join(root,f))
}else{
 const m=JSON.parse(read(path.join(root,"orca-plugin.json"))).contributes||{}
 for(const row of [...(m.panels||[]),...(m.customEditors||[])])if(row.entry)file(path.join(root,row.entry))
 function scan(dir){
  for(const x of fs.readdirSync(dir,{withFileTypes:true})){
   const f=path.join(dir,x.name)
   const rel=path.relative(root,f).split(path.sep).join("/")
   if(x.isDirectory()&&!/^(node_modules|\.git|test|tests|vendor|\.orca)$/.test(x.name)&&inside(f))scan(f)
   if(x.isFile()&&(/\.(tsx|jsx)$/.test(x.name)||/(?:^|\/)(?:ui|panel|editor|i18n|components|locales)[\/.-].*\.(?:ts|js|mjs)$|(?:copy|panel|i18n|editor)\.ts$/.test(rel))&&!/\.min\.|\.test\.|vendor|worker|\.d\.ts|node_modules/.test(rel))file(f)
  }
 }
 scan(root)
}
process.stdout.write(JSON.stringify({ranges,dicts,namespaces}))
