// 只回傳格局名稱及講義條件索引。不產生解讀文字。
import './natal_memo'
import {readFileSync} from 'node:fs'
import {generateChart} from '../data/raw/ziwei-doushu/lib/ziwei/algorithm'
import {detectPatterns} from '../data/raw/ziwei-doushu/lib/ziwei/patterns'
import {conditions} from '../configs/tianji_conditions.json'

const normalize=(s:string)=>s.replace(/.+化禄入命$/,'化禄入命').replace(/.+化忌入([命迁])$/,'化忌入$1')
const rows = JSON.parse(readFileSync(0,'utf8'))
const out=rows.map(([dayKey,hour,sex,leapMonth])=>{
    const year=Math.floor(dayKey/10000), month=Math.floor(dayKey/100)%100, day=dayKey%100
    const c=generateChart({year,month,day,hour,gender:sex===1?'male':'female'},{leapMonth})
    if(c.currentAge!==0) throw Error("禁止讀取當前虛歲")
    const patterns=[...new Set(detectPatterns(c).map(p=>normalize(p.name)))]
    const stars=new Map()
    for (const p of c.palaces) {
        const pal=({事业:'官禄',交友:'仆役',部属:'仆役'}[p.name.replace(/宫$/,'')]||p.name.replace(/宫$/,''))+'宫'
        for (const s of p.stars) stars.set(s.name,pal)
    }
    const notes=[]
    for (const [i,rule] of conditions.entries()) if(stars.get(rule.star)===rule.palace) notes.push(i)
    return [patterns,notes]
})
process.stdout.write(JSON.stringify(out))
