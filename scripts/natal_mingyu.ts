// 輸入只含干支、節氣、性別索引及事前定義的觀察年，沒有身分與結果。
import {readFileSync} from 'node:fs'
import {calculateBaziShensha} from '../data/raw/mingyu/src/systems/bazi/shensha'
import {calculateFortuneShensha} from '../data/raw/mingyu/src/systems/bazi/fortune-shensha'
import {getNayin, getVoidBranches, getHiddenStems, getStemWuxing, getBranchWuxing, getStemYinYang} from '../data/raw/mingyu/src/systems/ganzhi-foundation'
import {assessClimateRule} from '../data/raw/mingyu/src/systems/bazi/climate-match'
import {branchFormationGroups} from '../data/raw/mingyu/src/systems/bazi/natal-facts'
import details from '../data/raw/mingyu/src/systems/bazi/climate-details.json'
import conditions from '../data/raw/mingyu/src/systems/bazi/climate-rules.json'
import annual from '../data/raw/mingyu/src/systems/bazi/data/fortune-shensha-tables.json'

const pos=['year','month','day','hour']
const rules=conditions.filter(r=>Object.hasOwn(details,r.id))
if(rules.length!==362 || new Set(rules.map(x=>x.id)).size!==362) throw Error('調候來源條數不符')
const facts=new Map()
function pillar(gz:string) {
    if(!facts.has(gz)){
        const [gan,zhi]=gz
        facts.set(gz,{ganZhi:gz,gan,zhi,naYin:getNayin(gz),voidBranches:getVoidBranches(gz),
            hiddenStems:getHiddenStems(zhi),stemElement:getStemWuxing(gan),
            branchElement:getBranchWuxing(zhi),stemYinYang:getStemYinYang(gan)})
    }
    return facts.get(gz)
}
const buckets=new Map()
function evaluate(row) {
    const [gzs,term,gender,flow]=row
    if (gzs.length!==4) throw Error('需要四柱或完整時辰積分')
    const pillars=Object.fromEntries(pos.map((p,i)=>[p,pillar(gzs[i])]))
    const sex=gender===1?'male':gender===2?'female':undefined
    const a=calculateBaziShensha(pillars,sex)
    const stars=[...new Set([...a.entries,...a.global].map(e=>e.name))]
    const flowStars=flow?[...new Set(calculateFortuneShensha(pillars,[{id:'year',pillar:pillar(flow)}],sex).layers[0].entries.map(e=>e.name))]:[]
    const visibleStemSources=pos.map(pillar=>({pillar,stem:pillars[pillar].gan}))
    const hiddenStemSources=pos.map(pillar=>({pillar,branch:pillars[pillar].zhi,stems:pillars[pillar].hiddenStems}))
    const wuxingCounts={木:0,火:0,土:0,金:0,水:0}
    for (const p of pos) {
        wuxingCounts[pillars[p].stemElement]++
        wuxingCounts[pillars[p].branchElement]++
    }
    const branches=new Set(hiddenStemSources.map(r=>r.branch))
    const ctx={
        dayStem:pillars.day.gan,dayMaster:pillars.day.stemElement,monthBranch:pillars.month.zhi,hourBranch:pillars.hour.zhi,
        yearStem:pillars.year.gan,currentJieqi:term,visibleStemSources,hiddenStemSources,
        visibleStems:visibleStemSources.map(r=>r.stem),hiddenStems:hiddenStemSources.flatMap(r=>r.stems),
        formationWuxings:branchFormationGroups.filter(g=>[...g.members].every(b=>branches.has(b))).map(g=>g.element),
        wuxingCounts
    }
    const key=ctx.dayStem+ctx.monthBranch
    if (!buckets.has(key)) buckets.set(key,rules.map((r,i)=>[r,i]).filter(([r])=>
        r.months.includes(ctx.monthBranch)&&(!r.dayStems||r.dayStems.includes(ctx.dayStem))&&r.dayMasters.includes(ctx.dayMaster)))
    const matched=[]
    for (const [r,index] of buckets.get(key)) {
        const result=assessClimateRule(r,ctx)
        if (result.status==='资料不足') throw Error('條件依賴不完整')
        if (result.status==='满足') matched.push(index)
    }
    return [stars,flowStars,matched,a.included]
}
const input=JSON.parse(readFileSync(0,'utf8'))
const data=[]
let names=[]
for(const row of input){
    const [a,b,c,d]=evaluate(row)
    if(d.length>names.length) names=d
    data.push([a,b,c])
}
process.stdout.write(JSON.stringify({names,annual:annual.included,data}))
