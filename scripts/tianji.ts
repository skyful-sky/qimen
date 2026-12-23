import {readFileSync} from 'node:fs'
import {generateChart} from '../data/raw/ziwei-doushu/lib/ziwei/algorithm'
import {detectPatterns} from '../data/raw/ziwei-doushu/lib/ziwei/patterns'

const zhi = '子丑寅卯辰巳午未申酉戌亥'
const [leapMonth, rows] = JSON.parse(readFileSync(0, 'utf8'))
const charts = rows.map(([year, month, day, hour, gender]) => {
    const c = generateChart({year, month, day, hour, gender}, {leapMonth})
    return {
        life: zhi[c.mingGongBranch], body_palace: zhi[c.shenGongBranch],
        class: c.wuxingJuName, ziwei: zhi[c.ziweiPos],
        palaces: c.palaces.map(p => ({
            name: p.name, branch: zhi[p.branch], stem: p.stem, ages: p.daXianAge,
            stars: p.stars.map(s => ({name: s.name, sihua: s.siHua, brightness: s.brightness}))
        })),
        patterns: detectPatterns(c).map(({name, level, palaces, source}) => ({name, level, palaces, source}))
    }
})
process.stdout.write(JSON.stringify(charts))
