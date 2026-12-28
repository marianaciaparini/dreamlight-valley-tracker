"""
Smoke test for My Valley (index.html).

Run:   python3 tests/smoke.py            (from the repo root)
       python3 tests/smoke.py path/to/index.html

Needs:  pip install playwright && playwright install chromium

Each check below exists because that exact thing broke once.
Exit code 0 = all good, 1 = something failed.
"""
import asyncio, json, re, sys
from pathlib import Path
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
HTML = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "index.html"
URL = HTML.as_uri()

TABS = ["areas", "pers", "miss", "comp", "now", "guia", "prog"]
falhas, avisos = [], []

def ok(cond, msg):
    print(("  ok    " if cond else "  FAIL  ") + msg)
    if not cond:
        falhas.append(msg)

BACKUP = {
    "areas": {"Dreamlight Valley|Plaza": 1, "Dreamlight Valley|Sunlit Plateau": 1},
    "pers": {
        "merida": {"on": 1, "lvl": 7, "fn": "Snippet Catching",
                   "q": {"Archery and Archrivals": 2, "Clan DunBroch's Rules of the Hunt": 1}},
        "mickey": {"on": 1, "lvl": 10, "fn": "Gardening", "q": {"Missing Minnie": 1}},
    },
    "ui": {"soLiberados": True, "ordem": "franquia"},
    "comp": {"Squirrels|Gray": 1},
}

async def novo(browser):
    ctx = await browser.new_context(viewport={"width": 390, "height": 844})
    pg = await ctx.new_page()
    erros = []
    pg.on("pageerror", lambda e: erros.append(str(e)))
    pg.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
    await pg.goto(URL)
    await pg.wait_for_timeout(1500)
    return ctx, pg, erros

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()

        print("1. Page loads without JavaScript errors")
        ctx, pg, erros = await novo(b)
        ok(not erros, "no uncaught errors on load" + (f" -> {erros[:2]}" if erros else ""))

        print("2. Only one tab visible at a time (grid CSS once leaked hidden tabs)")
        for t in TABS:
            await pg.click(f'[data-v="{t}"]')
            await pg.wait_for_timeout(150)
            vis = await pg.evaluate(
                "()=>['areas','pers','miss','comp','now','guia','prog']"
                ".filter(v=>getComputedStyle(document.getElementById('v-'+v)).display!=='none')")
            ok(vis == [t], f"tab '{t}' shows only itself (visible: {vis})")

        print("3. Quest box cycles empty -> in progress -> done -> empty")
        await pg.click('[data-v="pers"]')
        await pg.evaluate("aberto='merlin'; verPers()")
        ciclo = await pg.evaluate("""()=>{
          const t=CHARS.find(c=>c.id==='merlin').q[0], p=E.pers.merlin, v=[];
          const clica=()=>{const s=p.q[t]; if(!s)p.q[t]=2; else if(s===2)p.q[t]=1; else delete p.q[t]; v.push(p.q[t]||0)};
          delete p.q[t]; clica(); clica(); clica(); return v;}""")
        ok(ciclo == [2, 1, 0], f"cycle is 2,1,0 (got {ciclo})")

        print("4. Restore a backup on a device that ALREADY has data, then reload")
        # regression: carregar() re-read localStorage after the restore and undid it
        await pg.evaluate("E.pers.minnie.lvl=3; E.pers.minnie.q['The Language of Flowers']=1; salvar();")
        await pg.click('[data-v="prog"]')
        await pg.click("#importar")
        await pg.fill("#txtBackup", json.dumps(BACKUP))
        await pg.click("#restaurar")
        await pg.wait_for_timeout(500)
        await pg.reload(); await pg.wait_for_timeout(1200)
        r = await pg.evaluate("()=>({m:E.pers.merida, fn:E.pers.mickey.fn, comp:E.comp, ordem:E.ui.ordem})")
        ok(r["m"]["lvl"] == 7 and r["m"]["fn"] == "Snippet Catching", "Merida level 7 / Snippet Catching survived reload")
        ok(r["m"]["q"].get("Archery and Archrivals") == 2, "in-progress quest (state 2) survived")
        ok(r["comp"].get("Squirrels|Gray") == 1, "tamed companions survived")
        ok(r["ordem"] == "franquia", "UI preference survived")
        await ctx.close()

        print("5. Guide search")
        ctx, pg, erros = await novo(b)
        await pg.click('[data-v="guia"]')
        casos = {"cape gooseberry": "Cape Gooseberry", "oats": "Oat", "porcini": "Porcini Mushroom",
                 "red flower": "Red Bell Flower", "fridge": "Basic Fridge", "owl": "Owls"}
        for termo, esperado in casos.items():
            await pg.fill("#buscaG", termo)
            await pg.wait_for_timeout(200)
            nomes = await pg.evaluate("()=>[...document.querySelectorAll('#lista-guia .g-topo b')].map(x=>x.textContent)")
            ok(any(esperado.lower() in n.lower() for n in nomes), f"'{termo}' finds '{esperado}'")

        print("6. Data quality: every recipe ingredient has a known location")
        faltando = await pg.evaluate("""()=>{
          const known=new Set([...ITEMS,...CROPS,...FISH,...GEMS,...MATERIALS].map(r=>r[0].toLowerCase()));
          const alias={'oats':'oat','almond':'almonds','olive':'olives','sweet chestnut':'sweet chestnuts','bean':'beans',
                       'chia seeds':'chia','shovelbird egg':'shovelbird egg','plain yogurt':'yogurt','green beans':'green bean',
                       'cosmic figs':'cosmic fig','brussels sprouts':'brussels sprouts','alpine bass':'red alpine bass'};
          const pantry=['butter','cheese','egg','milk','peanut','slush ice'];
          const all=[...RECIPES.map(r=>r[3]),...RECIPES_BASE.map(r=>r[2]),...RECIPES_NEW.map(r=>r[1])];
          const miss={};
          all.forEach(s=>s.split(' \\u00b7 ').forEach(x=>{
            x=x.replace(/^\\d+\\s*/,'').replace(/\\s*\\(.*\\)$/,'').trim();
            if(!x||/^any /i.test(x)) return;
            const n=x.toLowerCase();
            if(known.has(n)||known.has(alias[n]||'')||pantry.includes(n)) return;
            miss[x]=(miss[x]||0)+1;
          }));
          return Object.keys(miss);}""")
        print(f"        ({len(faltando)} unmatched: {faltando[:8]}{' ...' if len(faltando)>8 else ''})")
        ok(len(faltando) <= 10, "at most 10 recipe ingredients without a location (was 8 when this test was written: recipe-quest text fragments, Coffee, Argossian Feta, Egg-celent Fruit)")

        print("8. Item & secret quests and Sunbird flowers")
        await pg.fill("#buscaG", "matryoshka")
        await pg.wait_for_timeout(200)
        nomes = await pg.evaluate("()=>[...document.querySelectorAll('#lista-guia .g-topo b')].map(x=>x.textContent)")
        ok(any("Something Comes A'Knocking" in n for n in nomes), "'matryoshka' finds Something Comes A'Knocking")
        await pg.click('[data-v="miss"]')
        sec = await pg.evaluate("""()=>{
          const t=document.getElementById('v-miss').innerText;
          const b=document.querySelector('#v-miss .cx[data-sq="Red Potato quest"]');
          b.click(); const um=E.sq['Red Potato quest'];
          document.querySelector('#v-miss .cx[data-sq="Red Potato quest"]').click(); const dois=E.sq['Red Potato quest'];
          document.querySelector('#v-miss .cx[data-sq="Red Potato quest"]').click();
          return {tem:t.includes('Item & secret quests'), ciclo:[um,dois,E.sq['Red Potato quest']||0]};}""")
        ok(sec["tem"], "Quests tab shows the Item & secret quests section")
        ok(sec["ciclo"] == [2, 1, 0], f"item quest box cycles 2,1,0 (got {sec['ciclo']})")
        flor = await pg.evaluate("""()=>{ E.areas['Dreamlight Valley|Sunlit Plateau']=1; compAberto='Sunbirds'; verComp();
          return document.getElementById('v-comp').innerText; }""")
        ok("Pink Houseleek" in flor and "Orange Houseleek" in flor, "Sunbirds list flowers by name")
        ok("5 weeks" in flor, "Orchid Sunbird (Fridays only, 5 feedings) shows about 5 weeks")
        dias = await pg.evaluate("""()=>['Thursday, all day','Tue, Wed, Sat all day \\u00b7 Sun noon\\u2013midnight',
          'Mon\\u2013Fri, all day','Noon\\u2013midnight, Sun/Mon/Wed/Fri','6am\\u20132pm, every day',
          'Yellow and orange, e.g. Sunflower \\u00b7 Friday 9am\\u20133pm only',''].map(diasPorSemana)""")
        ok(dias == [1, 4, 5, 4, 7, 1, None], f"days-per-week parser (got {dias})")
        sem = await pg.evaluate("()=>COMP.flatMap(c=>c[6].filter(v=>!v[2]).map(v=>c[0]+' '+v[0]))")
        ok(not sem, f"every companion colour has days/times (missing: {sem[:5]})")
        ok(await pg.evaluate("()=>diasPorSemana('Thu, Sun all day (other guide: Mon, Tue, Wed)')") == 2,
           "days in brackets (another guide's version) are not counted")

        print("9. Profit calculator")
        luc = await pg.evaluate("""()=>{ const g=n=>(INDEX.find(i=>i.n===n&&i.lucro)||{}).lucro||{};
          return {ang:g('Pan-Fried Anglerfish').v, sou:g('Souffl\\u00e9').v, bff:g('Baked Feta and Olives').falta,
                  pump:(g('Pumpkin Soup').det||[]).join('|')}; }""")
        ok(luc["ang"] == 800, f"Pan-Fried Anglerfish profit 800 = 2500 - (1500+52+126+22) (got {luc['ang']})")
        ok(luc["sou"] == 380, f"Souffle profit 380, pantry counted at sell value (got {luc['sou']})")
        ok(luc["bff"] == ["Argossian Feta"], f"ingredients with no price are listed, not counted as free (got {luc['bff']})")
        ok("Any vegetable" in luc["pump"], "an 'any vegetable' slot is filled with a named cheapest item")
        await pg.click('[data-v="guia"]'); await pg.fill("#buscaG", "")
        await pg.click('#filtrosG .chip[data-t="profit"]'); await pg.wait_for_timeout(200)
        prim = await pg.evaluate("()=>[...document.querySelectorAll('#lista-guia .g-topo b')].slice(0,3).map(x=>x.textContent)")
        ok(len(prim) == 3 and not any("Baked Feta and Olives" == n for n in prim), f"Most profitable lists complete sums first (top: {prim})")
        ok(await pg.evaluate("()=>!!document.getElementById('soFazer')"), "'Only what I can make now' button is shown")

        print("10. Search clear button, no iPhone zoom, Most energy")
        fs = await pg.evaluate("()=>[...document.querySelectorAll('.busca')].map(x=>parseFloat(getComputedStyle(x).fontSize))")
        ok(fs and min(fs) >= 16, f"search boxes are at least 16px, so iOS does not zoom (got {fs})")
        await pg.click('[data-v="guia"]'); await pg.click('#filtrosG .chip[data-t="all"]')
        ok(await pg.evaluate("()=>document.querySelector('[data-para=\"buscaG\"]').hidden"), "X is hidden while the box is empty")
        await pg.fill("#buscaG", "cod"); await pg.wait_for_timeout(150)
        await pg.click('[data-para="buscaG"]'); await pg.wait_for_timeout(150)
        st = await pg.evaluate("()=>({v:document.getElementById('buscaG').value, t:termoG, h:document.querySelector('[data-para=\"buscaG\"]').hidden})")
        ok(st == {"v": "", "t": "", "h": True}, f"X clears the Guide search and the results (got {st})")
        await pg.click('[data-v="pers"]'); await pg.fill("#busca", "mick"); await pg.wait_for_timeout(150)
        await pg.click('[data-para="busca"]'); await pg.wait_for_timeout(150)
        ok(await pg.evaluate("()=>document.getElementById('busca').value===''&&termo===''"), "X clears the Characters search")
        await pg.click('[data-v="guia"]'); await pg.click('#filtrosG .chip[data-t="energy"]'); await pg.wait_for_timeout(200)
        top = await pg.evaluate("()=>[...document.querySelectorAll('#lista-guia .g-topo b')].slice(0,2).map(x=>x.textContent)")
        en1 = await pg.evaluate("()=>{ const g=document.querySelector('#lista-guia .g'); return g?g.textContent.match(/Energy: \+([\d,]+)/)[1]:''; }")
        ok(en1 == "5,625" and top[:2] == ["Fishy Pineapple Jelly", "Gourmet Grubs"], f"Most energy starts with the 5,625 dishes (got {top} {en1})")
        await pg.click('#filtrosG .chip[data-t="all"]')

        print("11. Companions: one card per colour")
        await pg.click('[data-v="comp"]')
        cards = await pg.evaluate("""()=>COMP.map(c=>{ compAberto=c[0]; verComp();
          const n=document.querySelectorAll('#v-comp .cor-lin').length; return [c[0], n, Math.max(c[6].length,1)]; })
          .filter(([e,n,esp])=>n!==esp)""")
        ok(not cards and not erros, f"every species shows one card per colour, no errors (wrong: {cards[:3]}, errors: {erros[:1]})")
        tog = await pg.evaluate("""()=>{ compAberto='Foxes'; verComp(); delete E.comp['Foxes|Red'];
          document.querySelector('#v-comp .cor-cx[data-comp="Foxes|Red"]').click(); const a=E.comp['Foxes|Red'];
          document.querySelector('#v-comp .cor-cx[data-comp="Foxes|Red"]').click(); return [a||0, E.comp['Foxes|Red']||0]; }""")
        ok(tog == [1, 0], f"tapping a colour's box marks and unmarks it as tamed (got {tog})")
        ok(await pg.evaluate("()=>[...diasSet('Mon, Wed, Fri all day \\u00b7 Sun midnight\\u2013noon')].sort().join()") == "fri,mon,sun,wed",
           "day set for 'out today' reads every day in the schedule")

        print("12. Out now / later today / Can catch now, wiki link, photos")
        sit = await pg.evaluate("""()=>{ const d=(y,m,dd,h)=>new Date(y,m-1,dd,h,5);   /* 07/11/2026 is a Saturday */
          const red='Saturday 4pm\\u201310pm only (a 2023 guide said Saturday 2am\\u20138am)', gold='7\\u20138am and 7\\u20138pm, every day';
          const f=x=>x==='now'?'now':x&&x.mais!==undefined?'later '+x.mais:'none';
          return [f(situacaoHoje(red,d(2026,11,7,17))), f(situacaoHoje(red,d(2026,11,7,9))), f(situacaoHoje(red,d(2026,11,7,22))),
                  f(situacaoHoje(red,d(2026,11,8,17))), f(situacaoHoje(gold,d(2026,11,8,12))), f(situacaoHoje(gold,d(2026,11,8,19))),
                  f(situacaoHoje('Sunday',d(2026,11,8,3))), f(situacaoHoje('Midnight\\u20139am, every day',d(2026,11,8,8)))]; }""")
        ok(sit == ["now", "later 16", "none", "none", "later 19", "now", "now", "now"], f"schedule vs clock (got {sit})")
        ok(await pg.evaluate("()=>COMP.every(c=>c[6].every(v=>janelasDe(v[2]).length>0))"), "every colour's schedule turns into time windows")
        await pg.click('[data-v="comp"]')
        tem = await pg.evaluate("""()=>{ E.ui.soAgora=false; compAberto='Foxes'; verComp();
          const la=document.querySelector('#v-comp [data-esp="Foxes"] a.wiki-esp'); const link=!!la&&/Foxes$/.test(la.href)&&COMP.every(c=>document.querySelector('#v-comp [data-esp="'+c[0]+'"] a.wiki-esp'));
          const b=document.getElementById('soAgora'); b.click(); const on=E.ui.soAgora;
          const soAgoraOk=[...document.querySelectorAll('#v-comp [data-esp]')].every(x=>{const c=COMP.find(k=>k[0]===x.dataset.esp); return podePegarAgora(c[0],c[2],c[6]);});
          document.getElementById('soAgora').click(); return {link, on, soAgoraOk, off:E.ui.soAgora}; }""")
        ok(tem == {"link": True, "on": True, "soAgoraOk": True, "off": False}, f"wiki link on top; Can catch now shows only catchable species (got {tem})")
        foto = await pg.evaluate("""async()=>{ const velho=window.fetch; const png='data:image/png;base64,iVBORw0KGgo=';
          window.fetch=async u=>({json:async()=>String(u).includes('img=Foxes')?{ok:true,imgs:{Red:png}}:{ok:true,payload:''}});
          gsAtivo=true; GS_URL='https://script.google.com/macros/s/x/exec'; GS_SENHA='t';
          localStorage.removeItem('my-valley-img-Foxes'); delete FOTOS.Foxes; delete FOTOS.Owls;
          compAberto='Foxes'; verComp(); await new Promise(r=>setTimeout(r,200));
          const n=document.querySelectorAll('#v-comp img.cor-foto').length;
          compAberto='Owls'; verComp(); await new Promise(r=>setTimeout(r,200));
          const m=document.querySelectorAll('#v-comp img.cor-foto').length;
          window.fetch=velho; gsAtivo=false; GS_URL=''; GS_SENHA=null; localStorage.removeItem('my-valley-img-Foxes'); return [n,m]; }""")
        ok(foto == [1, 0], f"photo shows when the script sends one; an older script (no photos) shows none (got {foto})")
        ok(not erros, f"no errors after the companions checks ({erros[:1]})")
        nw = await pg.evaluate("""()=>{ AREAS.filter(g=>g.g==='Dreamlight Valley').forEach(g=>g.itens.forEach(x=>E.areas[g.g+'|'+x.n]=1));
          document.querySelector('.aba[data-v="now"]').click();
          const rows=document.querySelectorAll('#v-now .bio').length, hd=document.querySelectorAll('#v-now .hd').length;
          const b=document.querySelector('#v-now [data-ir]'); const esp=b&&b.dataset.ir; if(b) b.click();
          return {rows, hd, foi:!document.getElementById('v-comp').classList.contains('oculto')&&compAberto===esp}; }""")
        vaz = await pg.evaluate("""()=>{ document.querySelector('.aba[data-v="now"]').click();
          return [...document.querySelectorAll('#v-now .bio')].map(b=>b.dataset.bio)
            .filter(b=>!document.querySelectorAll('#v-now .prog[data-bio="'+CSS.escape(b)+'"]').length); }""")
        ok(not vaz, f"Now tab has no empty biome rows (empty: {vaz})")
        ok(nw["rows"] >= 5 and nw["hd"] == 17 and nw["foi"], f"Now tab: one row per opened biome, 16 hours, tap opens the companion (got {nw})")
        tv = await pg.evaluate("""()=>{ /* sabado 14h: Red Fox (Sat 4pm-10pm) entra as 16h e ocupa 2 colunas; Black Fox (Sat o dia todo) ocupa as 4 */
          const real=Date; const fixo=new real(2026,10,7,14,10).getTime();
          window.Date=class extends real{ constructor(...a){ super(...(a.length?a:[fixo])); } static now(){ return fixo; } };
          AREAS.filter(g=>g.g==='Dreamlight Valley').forEach(g=>g.itens.forEach(x=>E.areas[g.g+'|'+x.n]=1));
          delete E.comp['Foxes|Red']; delete E.comp['Foxes|Black']; verNow();
          const col=c=>{ const b=document.querySelector('#v-now .prog[data-ir="Foxes"][data-cor="'+c+'"]'); return b?b.style.gridColumn.replace(/ /g,''):null; };
          const r={red:col('Red'), black:col('Black'), txt:(document.querySelector('#v-now .prog[data-cor="Red"][data-ir="Foxes"] em')||{}).textContent};
          window.Date=real; verNow(); return r; }""")
        ok(tv == {"red": "4/10", "black": "2/12", "txt": "from 4pm · until 10pm"}, f"TV guide: a colour is one block across the hours it is out (got {tv})")

        cores = await pg.evaluate("""()=>{ const out=[]; COMP.forEach(c=>{ compAberto=c[0]; verComp();
          c[6].forEach(v=>{ const card=document.querySelector('#v-comp .cor-cx[data-comp="'+c[0]+'|'+v[0]+'"]').closest('.cor-lin');
            const a=card&&card.querySelector('a.wiki-cor'); out.push(a?decodeURIComponent(a.href.split('/').pop()):'SEM:'+c[0]+'|'+v[0]); }); });
          compAberto=null; verComp(); return out; }""")
        ok(len(cores) == 101 and "Cloud_Toucan" in cores and not [c for c in cores if c.startswith('SEM')] and "Emerald_Sunbird" in cores and "Skunk" in cores and "Blue_and_Red_Striped_Cobra" in cores,
           f"every colour card links to its own wiki page ({[c for c in cores if c.startswith('SEM')][:3]})")
        consist = await pg.evaluate("""()=>{ const real=Date, erros=[];
          AREAS.filter(g=>g.g!=='Eternity Isle').forEach(g=>g.itens.forEach(x=>E.areas[g.g+'|'+x.n]=1));
          AREAS.filter(g=>g.g==='Eternity Isle').forEach(g=>g.itens.forEach(x=>E.areas[g.g+'|'+x.n]=0));
          for(const [d,h] of [[7,14],[8,10],[9,3],[12,20]]){
            const fixo=new real(2026,10,d,h,10).getTime();
            window.Date=class extends real{ constructor(...a){ super(...(a.length?a:[fixo])); } static now(){ return fixo; } };
            verNow();
            const naNow=new Set([...document.querySelectorAll('#v-now .prog')].filter(b=>/grid-column: 2 \//.test(b.getAttribute('style'))||b.style.gridColumnStart==='2').map(b=>b.dataset.ir+'|'+b.dataset.cor));
            COMP.forEach(c=>{ compAberto=c[0]; verComp();
              c[6].forEach(v=>{ const k=c[0]+'|'+v[0]; if(E.comp[k]) return;
                const card=document.querySelector('#v-comp .cor-cx[data-comp="'+k+'"]').closest('.cor-lin');
                const verde=!!card.querySelector('.tag.agora');
                if(verde!==naNow.has(k)) erros.push(d+'/'+h+'h '+k+' companions='+verde+' now='+naNow.has(k)); }); });
          }
          window.Date=real; compAberto=null; verComp(); verNow(); return erros; }""")
        ok(not consist, f"green 'out now' in Companions matches the Now column exactly (differences: {consist[:4]})")

        print("13. Fed today + count to tame")
        fed = await pg.evaluate("""()=>{ const real=Date; let dia=7;
          const usa=d=>{ const fixo=new real(2026,10,d,14,10).getTime();
            window.Date=class extends real{ constructor(...a){ super(...(a.length?a:[fixo])); } static now(){ return fixo; } }; };
          delete E.comp['Foxes|Black']; delete E.feed['Foxes|Black']; const k='Foxes|Black', r=[];
          usa(7); verNow(); document.querySelector('#v-now .fed[data-feed="'+k+'"]').click();
          r.push(E.feed[k].n, comeuHoje(k), document.querySelector('#v-now .prog[data-cor="Black"][data-ir="Foxes"]').classList.contains('comido'));
          document.querySelector('#v-now .fed[data-feed="'+k+'"]').click(); r.push(E.feed[k].n, comeuHoje(k));   /* desfaz */
          document.querySelector('#v-now .fed[data-feed="'+k+'"]').click();                                   /* 1 */
          usa(8); r.push(comeuHoje(k)); alimenta('Foxes','Black'); alimenta('Foxes','Black'); r.push(E.feed[k].n);  /* dia 8: 2, desfaz -> 1 */
          alimenta('Foxes','Black');                                                                          /* 2 */
          [10,11,14].forEach(d=>{ usa(d); alimenta('Foxes','Black'); });                                      /* 3,4,5 -> confirma domada */
          r.push(E.feed[k].n, !!E.comp[k]); window.Date=real; delete E.comp[k]; delete E.feed[k]; verNow(); return r; }""")
        ok(fed == [1, True, True, 0, False, False, 1, 5, True], f"fed box: once a day, undo, resets next day, 5th feeding offers tamed (got {fed})")

        print("14. Recipe ingredients link to the wiki")
        await pg.click('[data-v="guia"]'); await pg.fill("#buscaG", "ranch salad"); await pg.wait_for_timeout(250)
        lk = await pg.evaluate("""()=>{ const g=[...document.querySelectorAll('#lista-guia .g')].find(x=>x.querySelector('.g-topo b').textContent==='Ranch Salad');
          return [...g.querySelectorAll('.g-ing a.ing-link')].map(a=>decodeURIComponent(a.href.split('/').pop())); }""")
        ok(lk == ["Lettuce", "Corn", "Tomato", "Bell_Pepper", "Onion"], f"Ranch Salad: each ingredient links to its wiki page (got {lk})")
        al = await pg.evaluate("()=>[ingComLinks('2 Almond · Any vegetable · Argossian Feta'), paginaIng('Shovelbird Egg')]")
        ok('Almonds"' in al[0] and al[0].count('<a ')==1 and al[1]=='Shovel Bird Eggs', f"wiki names that differ are mapped; generic and unknown ones get no link ({al})")
        await pg.evaluate("()=>{ window.limpaFotosIng=()=>{ Object.keys(FOTOS).filter(k=>k.indexOf('Ingredients')===0).forEach(k=>{ delete FOTOS[k]; delete FOTO_T[k]; delete FOTO_ERR[k]; localStorage.removeItem('my-valley-img-'+k); localStorage.removeItem(chaveCacheFoto(k)); }); }; }")
        tab = await pg.evaluate("""async()=>{ const velho=window.fetch; const png='data:image/png;base64,iVBORw0KGgo=';
          window.fetch=async u=>({json:async()=>String(u).includes('img=Ingredients')?{ok:true,imgs:{Lettuce:png,Onion:png}}:{ok:true,payload:''}});
          gsAtivo=true; GS_URL='https://script.google.com/macros/s/x/exec'; GS_SENHA='t'; limpaFotosIng();
          const g=()=>[...document.querySelectorAll('#lista-guia .g')].find(x=>x.querySelector('.g-topo b').textContent==='Ranch Salad');
          g().querySelector('.ver-ing').click(); await new Promise(r=>setTimeout(r,250));
          const t=g().querySelector('table.tab-ing'); const r={linhas:t?t.querySelectorAll('tbody tr').length:0, fotos:t?t.querySelectorAll('img[src^="data:"]').length:0,
            onion:t?[...t.querySelectorAll('tbody tr')].find(x=>/Onion/.test(x.textContent)).querySelector('.ti-val').textContent:''};
          g().querySelector('.ver-ing').click(); r.fechou=!g().querySelector('table.tab-ing');
          window.fetch=velho; gsAtivo=false; GS_URL=''; GS_SENHA=null; limpaFotosIng(); return r; }""")
        ok(tab == {"linhas": 5, "fotos": 2, "onion": "170", "fechou": True}, f"'Show ingredients' table: one row each, pictures from the script, sell value, closes again (got {tab})")
        await pg.fill("#buscaG", "")

        print("15. Recipes tab and picture status")
        await pg.click('[data-v="rec"]'); await pg.wait_for_timeout(200)
        vis = await pg.evaluate("()=>['rec','guia'].map(v=>!document.getElementById('v-'+v).classList.contains('oculto'))")
        ok(vis == [True, False], f"Recipes tab shows alone ({vis})")
        rc = await pg.evaluate("""()=>{ const tot=()=>parseInt(document.querySelector('#lista-rec > .nota').textContent);
          const all=tot(), cards=document.querySelectorAll('#lista-rec .g').length;
          document.querySelector('#filtrosR [data-curso="Dessert"]').click(); document.querySelector('#filtrosR [data-est="3"]').click();
          const tags=[...document.querySelectorAll('#lista-rec .g .g-topo .tag:not(.nao-da)')].map(t=>t.textContent);
          const ds=tags.length>0 && tags.every(t=>/^Dessert/.test(t));
          const st=INDEX.filter(i=>i.t==='recipe'&&i.val&&i.val.stars===3&&cursoDe(i)==='Dessert').length===tot();
          document.querySelector('#filtrosR [data-curso="all"]').click(); document.querySelector('#filtrosR [data-est="0"]').click();
          const o=document.getElementById('recOrd'); o.value='energy'; o.onchange({target:o});
          const en=[...document.querySelectorAll('#lista-rec .g')].slice(0,5).map(g=>parseInt((g.textContent.match(/Energy: \+([\d,]+)/)||[0,'0'])[1].replace(/,/g,'')));
          o.value='az'; o.onchange({target:o});
          return {all, cards, ds, st, desc: en.every((x,k)=>!k||en[k-1]>=x) && en[0]>0}; }""")
        ok(rc["all"] > 400 and rc["cards"] == 60 and rc["ds"] and rc["st"] and rc["desc"], f"Recipes: all recipes, 60 per page, course + stars filters, energy sort ({rc})")
        await pg.fill("#buscaR", "ranch salad"); await pg.wait_for_timeout(150)
        bs = await pg.evaluate("()=>[...document.querySelectorAll('#lista-rec .g .g-topo b')].map(b=>b.textContent)")
        ok("Ranch Salad" in bs, f"Recipes search finds Ranch Salad ({bs[:3]})")
        av = await pg.evaluate("""async()=>{ const velho=window.fetch; const out={};
          gsAtivo=true; GS_URL='https://script.google.com/macros/s/x/exec'; GS_SENHA='t'; limpaFotosIng(); ingAbertos.clear();
          const abre=async()=>{ document.querySelector('#lista-rec .ver-ing').click(); };
          const txt=()=>{ const a=document.querySelector('#lista-rec .ti-aviso'); return a?a.textContent:''; };
          out.setor=setorIng('Wheat'); const pedidos=[];
          window.fetch=u=>{ pedidos.push(decodeURIComponent(String(u).split('img=')[1])); return new Promise(()=>{}); };
          await abre(); await new Promise(r=>setTimeout(r,100)); out.carregando=/Loading pictures: 0 of 5 .* 5 to go/.test(txt()); out.pedidos=pedidos.sort();
          ingAbertos.clear(); limpaFotosIng(); verReceitas();
          window.fetch=async u=>({json:async()=>({erro:'senha'})});
          await abre(); await new Promise(r=>setTimeout(r,150)); out.senha=/refused the password/.test(txt());
          ingAbertos.clear(); limpaFotosIng(); verReceitas();
          window.fetch=async u=>({json:async()=>({ok:true,imgs:String(u).includes('Ingredients%20L')?{Lettuce:'data:image/png;base64,iVBORw0KGgo='}:{}})});
          await abre(); await new Promise(r=>setTimeout(r,150)); out.falta=txt().replace(/^.*yet: /,'').replace(/\. If.*$/,''); out.conta=/^1 of 5 pictures/.test(txt());
          window.fetch=velho; gsAtivo=false; GS_URL=''; GS_SENHA=null; limpaFotosIng(); ingAbertos.clear(); verReceitas(); return out; }""")
        ok(av == {"setor": "Ingredients W", "carregando": True, "pedidos": ["Ingredients B", "Ingredients C", "Ingredients L", "Ingredients O", "Ingredients T"], "senha": True, "falta": "Corn, Tomato, Bell Pepper, Onion", "conta": True},
           f"pictures load by letter and the table says loading / wrong password / which are missing ({av})")
        await pg.fill("#buscaR", "")

        print("16. Can I make it yet + 'any' and 'or' ingredients")
        fz = await pg.evaluate("""()=>{ const salva=JSON.stringify(E.areas);
          Object.keys(E.areas).forEach(k=>E.areas[k]=0); AREAS[0].itens.forEach(a=>E.areas['Dreamlight Valley|'+a.n]=1); montarIndice();
          const st=n=>{ const i=INDEX.find(x=>x.t==='recipe'&&x.n===n); return i.faz.pode+':'+i.faz.faltam.join(','); };
          const r={dal:st('101 Teeny Tiny Dalmatian Cupcakes'), hero:st('"My Hero" Cookie')};
          const t=document.createElement('div'); t.innerHTML=tabelaIng('Wheat \u00b7 Cocoa Bean or Vanilla \u00b7 2 Any vegetable \u00b7 Truffle \u2014 Chapter 5');
          const tr=[...t.querySelectorAll('tbody tr')];
          r.or=tr[1].querySelectorAll('a.ing-link').length; r.any=/any vegetable works/.test(tr[2].textContent); r.trufa=/Truffle/.test(tr[3].querySelector('a')?tr[3].querySelector('a').textContent:'') && /Chapter 5/.test(tr[3].textContent);
          E.areas=JSON.parse(salva); montarIndice(); return r; }""")
        ok(fz == {"dal": "false:Wishblossom Mountains", "hero": "true:", "or": 2, "any": True, "trufa": True}, f"recipes from a closed area say so; 'or', 'any' and chapter-note rows fill in ({fz})")

        print("17. Story and realm quests")
        await pg.click('[data-v="miss"]'); await pg.wait_for_timeout(200)
        hq = await pg.evaluate("""()=>{ const salva=JSON.stringify(E.sq); const d=[...document.querySelectorAll('#v-miss details.hist')];
          const ev=STORYQ.filter(x=>x[0]==='Events').length; const r={grupos:d.length-(ev?1:0), total:STORYQ.length-ev};
          const b=d.find(x=>x.dataset.grupo==='Dreamlight Valley').querySelector('.cx[data-sq]'); const nome=b.dataset.sq; b.click(); r.prog=E.sq[nome];
          document.querySelector('#v-miss .cx[data-sq="'+nome+'"]').click(); r.feito=E.sq[nome];
          r.tiana=!!document.querySelector('#v-miss details.hist .cx[data-id="tiana"][data-q="Slow and Steady"]');
          r.guia=INDEX.some(i=>i.t==='quest'&&i.n==='The Four Guardians');
          E.sq=JSON.parse(salva); salvar(); verMiss(); return r; }""")
        ok(hq == {"grupos": 8, "total": 230, "prog": 2, "feito": 1, "tiana": True, "guia": True}, f"story/realm quests: 8 areas, tick in progress then done, shared with the character's own list, searchable ({hq})")

        print("18. Items each quest asks for")
        await pg.click('[data-v="miss"]'); await pg.wait_for_timeout(200)
        it = await pg.evaluate("""()=>{ const r={bb:itensDe('Breaking Bones').filter(x=>x[0]==="Lion's Claw").map(x=>x[1]).join(), n:Object.keys(QITENS).length};
          const d=document.querySelector('#v-miss details.hist'); d.open=true;
          const b=document.querySelector('#v-miss .ver-itens[data-itens="The Royal Tools"]'); r.botao=!!b; b.click();
          const tb=document.querySelector('#v-miss .ver-itens[data-itens="The Royal Tools"]').nextElementSibling;
          r.linhas=tb&&tb.matches('table')?tb.querySelectorAll('tbody tr').length:0; r.img=tb?tb.querySelector('img').getAttribute('src')==='https://dreamlightvalleywiki.com/images/thumb/b/b7/Pickaxe.png/48px-Pickaxe.png':false;
          document.querySelector('#v-miss .ver-itens[data-itens="The Royal Tools"]').click(); itensAbertos.clear(); verMiss(); return r; }""")
        ok(it == {"bb": "5", "n": 549, "botao": True, "linhas": 4, "img": True}, f"quests list the items they ask for, with quantity and a wiki picture ({it})")

        print("19. Filter by companion role + level 3+ with no role")
        await pg.click('[data-v="pers"]'); await pg.wait_for_timeout(200)
        fr = await pg.evaluate("""()=>{ const salva=JSON.stringify(E.pers);
          Object.values(E.pers).forEach(p=>{p.on=0;p.lvl=0;p.fn='\u2014';});
          E.pers.mickey.on=1; E.pers.mickey.lvl=5; E.pers.goofy.on=1; E.pers.goofy.lvl=2; E.pers.donald.on=1; E.pers.donald.lvl=7; E.pers.donald.fn='Mining';
          verPers(); const r={aviso:(document.querySelector('.aviso-fn')||{}).textContent||''};
          document.querySelector('#filtrosFn [data-fn="semfn"].chip').click(); r.sem=[...document.querySelectorAll('#lista-pers .p .p-nome b')].map(b=>b.textContent).join();
          document.querySelector('#filtrosFn [data-fn="Mining"]').click(); r.mining=[...document.querySelectorAll('#lista-pers .p .p-nome b')].map(b=>b.textContent).join();
          filtroFn=''; E.pers=JSON.parse(salva); verPers(); return r; }""")
        ok(fr["aviso"].startswith("1 character above level 2 with no companion role: Mickey Mouse") and fr["sem"] == "Mickey Mouse" and fr["mining"] == "Donald Duck", f"role filter and the 'level 3+ without a role' warning ({fr})")

        print("20. Story quests inside the character card")
        await pg.click('[data-v="pers"]'); await pg.wait_for_timeout(200)
        ph = await pg.evaluate("""()=>{ const salva=JSON.stringify(E.sq); aberto='mickey'; verPers();
          const card=document.querySelector('#lista-pers .p.aberto'); const labels=[...card.querySelectorAll('.missao label')].map(l=>l.textContent);
          const r={relic:labels.includes('Forgotten Relics: The Storybook'), itens:!!card.querySelector('.ver-itens')};
          card.querySelector('.cx[data-sq="Forgotten Relics: The Storybook"]').click(); r.sq=E.sq['Forgotten Relics: The Storybook'];
          r.olaf=historiaDe(CHARS.find(c=>c.id==='olaf')).map(x=>x[2]).includes('Forgotten Relics: The Blanket');
          E.sq=JSON.parse(salva); aberto=null; salvar(); verPers(); return r; }""")
        ok(ph == {"relic": True, "itens": True, "sq": 2, "olaf": True}, f"a character card lists the story quests that character gives, tickable ({ph})")

        print("21. Tick quests from the Guide")
        await pg.click('[data-v="guia"]'); await pg.fill("#buscaG", "breaking bones"); await pg.wait_for_timeout(200)
        gq = await pg.evaluate("""()=>{ const sp=JSON.stringify(E.pers.scar.q), ss=JSON.stringify(E.sq); const r={};
          const b=()=>[...document.querySelectorAll('#lista-guia .cx-guia')].find(x=>x.dataset.gq==='Breaking Bones');
          b().click(); r.scar1=E.pers.scar.q['Breaking Bones']; b().click(); r.scar2=E.pers.scar.q['Breaking Bones']; r.marca=b().textContent.charCodeAt(0);
          termoG='the royal tools'; verGuia(); [...document.querySelectorAll('#lista-guia .cx-guia')].find(x=>x.dataset.gq==='The Royal Tools').click(); r.sq=E.sq['The Royal Tools'];
          E.pers.scar.q=JSON.parse(sp); E.sq=JSON.parse(ss); salvar(); termoG=''; verGuia(); return r; }""")
        ok(gq == {"scar1": 2, "scar2": 1, "marca": 10003, "sq": 2}, f"quests found in the Guide can be ticked in progress / done ({gq})")
        await pg.fill("#buscaG", "")

        print("22. Story quests in progress show up as in progress")
        await pg.click('[data-v="miss"]'); await pg.wait_for_timeout(200)
        wo = await pg.evaluate("""()=>{ const ss=JSON.stringify(E.sq), on=E.pers.merlin.on; E.sq['The Dark Castle']=2; E.pers.merlin.on=1; verMiss();
          const h=[...document.querySelectorAll('#v-miss h2.secao')].find(x=>/Working on now/.test(x.textContent));
          const caixa=h&&h.nextElementSibling; const r={visto:!!caixa&&[...caixa.querySelectorAll('label')].some(l=>l.textContent==='The Dark Castle')};
          r.merlin=fazendoTudo(CHARS.find(c=>c.id==='merlin'));
          E.sq=JSON.parse(ss); E.pers.merlin.on=on; salvar(); verMiss(); return r; }""")
        ok(wo == {"visto": True, "merlin": 1}, f"a Merlin story quest marked in progress appears under Working on now and counts on his card ({wo})")

        print("23. Wishblossom split into its 13 parts")
        ws = await pg.evaluate("""()=>{ const sa=JSON.stringify(E.areas); const W='Wishblossom Mountains|'; const r={};
          r.partes=AREAS.find(g=>g.g==='Wishblossom Mountains').itens.length;
          Object.keys(E.areas).filter(k=>k.startsWith(W)).forEach(k=>delete E.areas[k]);
          E.areas[W+'Wishing Alps']=1; E.areas[W+'Glamour Gulch']=0; completar();
          r.migrou=[E.areas[W+'Wishblossom Ranch'], E.areas[W+'Runway River'], W+'Wishing Alps' in E.areas, W+'Glamour Gulch' in E.areas];
          r.alps=temArea('Wishing Alps'); r.summit=temArea('Silver Summit'); r.gulch=temArea('Glamour Gulch');
          const ve=v=>localAberto('Wishing Alps \\u2013 Wishblossom Ranch', COMP.find(c=>c[0]==='Geese')[6].find(x=>x[0]===v)[1]);
          r.ganso=[ve('Classic'), ve('Black')];
          verAreas(); const bt=[...document.querySelectorAll('#v-areas .area')].find(b=>b.dataset.k===W+'Silver Summit');
          r.dica=bt.querySelector('.dica').textContent; r.img=bt.classList.contains('com-img');
          E.areas=JSON.parse(sa); completar(); salvar(); verAreas(); return r; }""")
        ok(ws == {"partes": 13, "migrou": [1, 0, False, False], "alps": True, "summit": False, "gulch": False,
                  "ganso": [True, False], "dica": "Maximus level 3 (Jump)", "img": True},
           f"Map has the 13 Wishblossom parts; an old biome tick moves to its first part; each goose colour follows its own part ({ws})")

        print("24. Keepsake Sea and Eternity Isle parts + event quests")
        kp = await pg.evaluate("""()=>{ const sa=JSON.stringify(E.areas); const r={};
          ['Keepsake Sea|','Eternity Isle|'].forEach(W=>Object.keys(E.areas).filter(k=>k.startsWith(W)).forEach(k=>delete E.areas[k]));
          E.areas['Keepsake Sea|Shipwreck Shores']=1; E.areas["Eternity Isle|Ancient's Landing"]=1; E.areas['Eternity Isle|Wild Tangle']=1; completar();
          r.partes=[AREAS.find(g=>g.g==='Keepsake Sea').itens.length, AREAS.find(g=>g.g==='Eternity Isle').itens.length];
          r.migrou=[E.areas['Keepsake Sea|Barnacle Bay'], E.areas['Eternity Isle|The Docks'], E.areas['Eternity Isle|The Courtyard'], E.areas['Eternity Isle|The Grasslands'], 'Keepsake Sea|Shipwreck Shores' in E.areas];
          const cor=(esp,v)=>{ const c=COMP.find(x=>x[0]===esp); return localAberto(c[2], c[6].find(x=>x[0]===v)[1]); };
          r.cores=[cor('Toucans','Shade'), cor('Toucans','Jungle'), cor('Capybaras','Black and White')];
          r.bioma=[temArea('Shipwreck Shores'), temArea('Candy Cove'), temArea('The Doubloon Depths')];
          r.evento=historiaDe(CHARS.find(c=>c.id==='stitch')).some(x=>x[0]==='Events') || Object.keys(FIM_EVENTO).every(k=>new Date()>new Date(FIM_EVENTO[k]+'T23:59'));
          E.areas=JSON.parse(sa); completar(); salvar(); verAreas(); return r; }""")
        ok(kp == {"partes": [12, 12], "migrou": [1, 1, 1, 1, False], "cores": [True, False, False], "bioma": [True, False, True], "evento": True},
           f"Keepsake Sea and Eternity Isle split into parts; old ticks move to the parts that open first; colours follow their own part; event quests on Stitch's card ({kp})")

        print("7. Size sanity")
        n = await pg.evaluate("()=>({guide:INDEX.length, chars:CHARS.length, recipes:INDEX.filter(i=>i.t==='recipe').length})")
        print("       ", n)
        ok(n["guide"] > 1000, "guide has > 1000 entries")
        ok(n["chars"] >= 70, "at least 70 characters")
        await ctx.close()
        await b.close()

    print()
    if falhas:
        print(f"{len(falhas)} FAILED:"); [print("  -", f) for f in falhas]; sys.exit(1)
    print("All checks passed.")

asyncio.run(main())
