// 只在單次排盤子程序使用。星曜條件不依賴今天虛歲，固定為零，杜絕查詢時刻。
const bridge = require('iztro/lib/astro/astro')
for (const name of ['bySolar','byLunar']) {
    const original=bridge[name]
    bridge[name]=function(...args){
        const chart=original.apply(this,args)
        chart.horoscope=()=>({age:{nominalAge:0}})
        return chart
    }
}

// 只緩存相同年月日時分秒，不以一日或時支取代交節的一刻。
if (!process.argv.includes('--no-memo')) {
    const p=require('lunar-typescript').Solar.prototype
    const native=p.getLunar
    const values=new Map()
    p.getLunar=function(){
        const key=this.toYmdHms()
        if (!values.has(key)){
            if (values.size>=48) values.clear()
            values.set(key,native.call(this))
        }
        return values.get(key)
    }
    const js=require('lunar-javascript').Solar
    for (const method of ['fromYmd','fromYmdHms']) {
        const get=js[method]
        const memo=new Map()
        js[method]=function(...args){
            const key=args.join('-')
            const solar=get.apply(this,args)
            const original=solar.getLunar
            solar.getLunar=function(){
                if (!memo.has(key)){
                    if (memo.size>=36) memo.clear()
                    memo.set(key,original.call(this))
                }
                return memo.get(key)
            }
            return solar
        }
    }
}
// 反查翻譯詞典是純函數。正查只取已知語言、無動態參數的普通字串。
if (!process.argv.includes('--no-memo')) {
    const i18n=require('iztro/lib/i18n')
    for (const name of ['kot','t']) {
        const original=i18n[name], memo=new Map()
        i18n[name]=function(value,k){
            if (typeof value!=='string' || (k!==undefined && (name==='t'||typeof k!=='string')))
                return original.call(this,value,k)
            const key=JSON.stringify([i18n.getLanguage(),value,k])
            if (!memo.has(key)) memo.set(key,original.call(this,value,k))
            return memo.get(key)
        }
    }
}
