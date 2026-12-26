// 天紀四化固定。只輸出本命四化所在支與十二宮結構，無解讀文字或當前時間。
import './natal_memo'
import {readFileSync} from 'node:fs'
import {generateChart} from '../data/raw/ziwei-doushu/lib/ziwei/algorithm'

const good = new Set(['左辅','右弼','文昌','文曲','天魁','天钺'])
const bad = new Set(['擎羊','陀罗','火星','铃星','地空','地劫'])
const houses=['命','兄弟','夫妻','子女','财帛','疾厄','迁移','仆役','官禄','田宅','福德','父母']
const input=JSON.parse(readFileSync(0,'utf8'))
const compact = input.map(([dayKey,hour,sex])=>{
    const c=generateChart({year:Math.floor(dayKey/10000),month:Math.floor(dayKey/100)%100,day:dayKey%100,hour,gender:sex===1?'male':'female'}, {leapMonth:'split'})
    if(c.currentAge!==0) throw Error("不可使用系統時刻")
    const branch=Array(12).fill(-1), from=Array(12).fill(-1), tags=Array(4).fill(-1)
    const aids=Array(12).fill(0), sha=Array(12).fill(0), majors=Array(12).fill(0)
    for (const p of c.palaces){
        const h=p.name.replace(/宫$/,'')
        const name=({'事业':'官禄','交友':'仆役','部属':'仆役'}[h]||h)
        const idx=houses.indexOf(name)
        if (idx<0 || branch[idx]!==-1 || !p.daXianAge || p.daXianAge[1]-p.daXianAge[0]!==9) throw Error('十二宮資料不完整')
        branch[idx]=p.branch
        from[p.branch]=p.daXianAge[0]
        for(const s of p.stars){
            if(s.siHua){
                const j='禄权科忌'.indexOf(s.siHua)
                if(j<0 || tags[j]!==-1) throw Error('四化資料不完整')
                tags[j]=p.branch
            }
            if(good.has(s.name)) aids[idx]=1
            if(bad.has(s.name)) sha[idx]=1
            if(s.type==='major') majors[idx]=1
        }
    }
    if(tags.includes(-1) || branch.includes(-1) || from.includes(-1)) throw Error('落宮不完整')
    return [...branch,...from,...tags,...aids,...sha,...majors,c.shenGongBranch]
})
process.stdout.write(JSON.stringify(compact))
