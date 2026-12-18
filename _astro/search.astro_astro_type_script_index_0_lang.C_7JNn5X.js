function e(e){return e.replace(/[&<>"']/g,e=>({"&":`&amp;`,"<":`&lt;`,">":`&gt;`,'"':`&quot;`,"'":`&#39;`})[e])}function t(e){let t=e;for(let e=0;e<2;e++){let e=t.replace(/&amp;/g,`&`).replace(/&lt;/g,`<`).replace(/&gt;/g,`>`).replace(/&quot;/g,`"`).replace(/&apos;/g,`'`).replace(/&#(\d+);/g,(e,t)=>String.fromCodePoint(Number(t))).replace(/&#x([0-9a-f]+);/gi,(e,t)=>String.fromCodePoint(parseInt(t,16)));if(e===t)break;t=e}return t}function n(n,r){return e(t(n)).replace(/(https?:\/\/[^\s<]+)/g,`<a href="$1" target="_blank" rel="noopener noreferrer">$1</a>`).replace(/(?<![\w/&])#[\u20DD]*([\w\uAC00-\uD7A3]+)/g,(t,n)=>{let i=r[n.toLowerCase()];return i?`<a class="tag-link" href="/search?tag=${encodeURIComponent(i)}" data-search-tag="${e(i)}">#${n}</a>`:`<a href="https://x.com/hashtag/${encodeURIComponent(n)}" target="_blank" rel="noopener noreferrer">#${n}</a>`}).replace(/(?<![\w/])(@[\w\uAC00-\uD7A3]+)/g,(e,t)=>`<a href="https://x.com/${encodeURIComponent(t.slice(1))}" target="_blank" rel="noopener noreferrer">${t}</a>`).replace(/\n/g,`<br>
`)}function r(t,n){return t.map(t=>{if(t[0]===`p`){let r=t[1],i=r.lastIndexOf(`.`),a=i>=0?r.slice(0,i):r,o=i>=0?r.slice(i+1):`jpg`,s=`https://pbs.twimg.com/media/${a}?format=jpg&name=medium`,c=`https://pbs.twimg.com/media/${a}?format=${o}&name=orig`;return`
          <div class="grid-item">
            <a data-fancybox="${e(n)}" href="${e(c)}">
              <img src="${e(s)}" alt="Post media" loading="lazy" />
            </a>
          </div>`}if(t[0]===`P`){let r=t[1],i=t[2]||t[1];return`
          <div class="grid-item">
            <a data-fancybox="${e(n)}" href="${e(r)}">
              <img src="${e(i)}" alt="Post media" loading="lazy" />
            </a>
          </div>`}return`
        <div class="grid-item">
          <div class="video-wrapper">
            <video controls preload="none" poster="${e(t[2])}" referrerpolicy="same-origin">
              <source src="${e(t[1])}" type="video/mp4" />
            </video>
          </div>
        </div>`}).join(``)}function i(t,i){let a=`https://x.com/${encodeURIComponent(t.a)}/status/${encodeURIComponent(t.i)}`;return`
    <article class="post-container">
      <div class="post-text-container">${n(t.x,i.aliases)}</div>
      <div class="post-media-container">
        <div class="grid">${r(t.m,i.galleryId)}</div>
      </div>
      <div class="post-footer">
        <div class="footer-buttons">
          <button class="copy-link-button" data-copy-link="${e(a)}" type="button" title="Copy link">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
              <path d="M18 16.08c-.76 0-1.44.3-1.96.77L8.91 12.7c.05-.23.09-.46.09-.7s-.04-.47-.09-.7l7.05-4.11c.54.5 1.25.81 2.04.81 1.66 0 3-1.34 3-3s-1.34-3-3-3-3 1.34-3 3c0 .24.04.47.09.7L8.04 9.81C7.5 9.31 6.79 9 6 9c-1.66 0-3 1.34-3 3s1.34 3 3 3c.79 0 1.5-.31 2.04-.81l7.12 4.16c-.05.21-.08.43-.08.65 0 1.61 1.31 2.92 2.92 2.92s2.92-1.31 2.92-2.92c0-1.61-1.31-2.92-2.92-2.92z"/>
            </svg>
            <span class="tooltiptext">Copied Link</span>
          </button>
          <a class="post-link" href="${e(a)}" target="_blank" rel="noopener noreferrer" title="View on X">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
              <path d="M22.46 6c-.77.35-1.6.58-2.46.69.88-.53 1.56-1.37 1.88-2.38-.83.5-1.75.85-2.72 1.05C18.37 4.5 17.26 4 16 4c-2.35 0-4.27 1.92-4.27 4.29 0 .34.04.67.11.98C8.28 9.09 5.11 7.38 3 4.79c-.37.63-.58 1.37-.58 2.15 0 1.49.75 2.81 1.91 3.56-.71 0-1.37-.2-1.95-.5v.03c0 2.08 1.48 3.82 3.44 4.21a4.22 4.22 0 0 1-1.93.07 4.28 4.28 0 0 0 4 2.98 8.521 8.521 0 0 1-5.33 1.84c-.34 0-.68-.02-1.02-.06C3.44 20.29 5.7 21 8.12 21 16 21 20.33 14.46 20.33 8.79c0-.19 0-.37-.01-.56.84-.6 1.56-1.36 2.14-2.23z"/>
            </svg>
          </a>
        </div>
      </div>
    </article>
  `}function a(t,n){let r=t.t.map(t=>`
		<button 
			type="button" 
			class="pill" 
			data-search-tag="${e(t)}"
		 	data-member="${e(t.toLowerCase())}">${e(t)}
		</button>`).join(``);return`
    <section class="author-container search-card">
      <div class="post-header">
        <div class="post-header-left">
          <button type="button" class="author-jump" data-search-author="${e(t.a)}">
            ${e(t.a)}
          </button>
          <span class="muted">·</span>
          <a href="/events/${e(t.d)}/" class="event-jump">${e(t.d)}</a>
        </div>
        <div class="post-tags">${r}</div>
      </div>
      ${i(t,{galleryId:`post-${t.i}`,aliases:n})}
    </section>
  `}var o=null,s=``,c=null,l=0,u=[],d=0,f=0,p,m=new Map,h=document.getElementById(`tag-pills`),g=document.getElementById(`filter-date`),_=document.getElementById(`filter-author`),v=document.getElementById(`filter-text`),y=document.getElementById(`clear-filters`),b=document.getElementById(`selected-event-info`),x=document.getElementById(`status-text`),S=document.getElementById(`results`),C=document.getElementById(`load-more`);async function w(e){if(m.has(e))return m.get(e);let t=await fetch(e);if(!t.ok)throw Error(`Failed to fetch ${e} (${t.status})`);let n=await t.json();return m.set(e,n),n}function T(t,n,r,i){let a=[],o=0,s=-1,c=()=>{if(o>=a.length)return;let t=a.slice(o,o+50);n.insertAdjacentHTML(`beforeend`,t.map((t,n)=>`
              <button
                type="button"
                class="combo-item"
                tabindex="-1"
                data-value="${e(t.value)}"
                data-idx="${o+n}"
              >
                <span class="combo-main">${e(t.label)}</span>
                <span class="combo-sub">${e(t.sub)}</span>
              </button>`).join(``)),o+=t.length},l=()=>{let e=t.value.trim().replace(/^@/,``).toLowerCase();a=e?r.filter(t=>t.searchText.includes(e)):r,n.innerHTML=``,o=0,s=-1,a.length===0?n.hidden=!0:(c(),n.scrollTop=0,n.hidden=!1)},u=()=>{n.hidden=!0,s=-1},d=e=>{t.value=e,u(),i()};t.addEventListener(`focus`,l),t.addEventListener(`input`,l),n.addEventListener(`scroll`,()=>{n.scrollTop+n.clientHeight>=n.scrollHeight-40&&c()}),n.addEventListener(`mousedown`,e=>{let t=e.target.closest(`.combo-item`);t&&(e.preventDefault(),d(t.dataset.value||``))}),t.addEventListener(`keydown`,e=>{if(n.hidden)return;let t=n.querySelectorAll(`.combo-item`);if(t.length){if(e.key===`ArrowDown`)e.preventDefault(),s=Math.min(s+1,t.length-1);else if(e.key===`ArrowUp`)e.preventDefault(),s=Math.max(s-1,0);else if(e.key===`Enter`&&s>=0){e.preventDefault(),d(t[s].dataset.value||``);return}else if(e.key===`Escape`||e.key===`Tab`){u();return}else return;t.forEach((e,t)=>e.classList.toggle(`is-highlighted`,t===s)),t[s]?.scrollIntoView({block:`nearest`})}});let f=t.closest(`.combo-wrap`);document.addEventListener(`pointerdown`,e=>{n.hidden||f&&f.contains(e.target)||u()})}function E(e){if(!o)return``;let t=e.trim().replace(/^#/,``);return t?o.tags[t]?t:o.aliases[t.toLowerCase()]||``:``}function D(e,t,n){if(!o)return null;if(e&&o.events[e])return{totalChunks:1,fetchChunk:async()=>(await w(`/data/events/${e}.json`)).posts};let r=n.trim().replace(/^@/,``).toLowerCase(),i=t?o.tags[t]:void 0,a=r?o.authors[r]:void 0;return a&&(!i||a.c<=i.c)&&a?a.b===void 0?{totalChunks:a.k||1,fetchChunk:e=>w(`/data/authors/${a.h}/${e}.json`)}:{totalChunks:1,fetchChunk:async()=>(await w(`/data/authors-small/${a.b}.json`))[r]||[]}:i?{totalChunks:i.k,fetchChunk:e=>w(`/data/tags/${i.h}/${e}.json`)}:null}function O(t){if(!o||!t||!o.events[t]){b.hidden=!0,b.innerHTML=``;return}let n=o.events[t].map(t=>`<span class="info-chip">${e(t.eng)} <span class="muted">${e(t.kor)}</span></span>`).join(``);b.innerHTML=`
      <a href="/events/${e(t)}/" class="info-date-link">${e(t)} ↗</a>
      <div class="info-chips">${n}</div>
    `,b.hidden=!1}function k(e,t,n,r){let i=new URLSearchParams;t&&i.set(`tag`,t),e&&i.set(`date`,e),n&&i.set(`author`,n),r&&i.set(`q`,r);let a=i.toString();history.replaceState(null,``,a?`?${a}`:location.pathname)}function A(){h.querySelectorAll(`.pill`).forEach(e=>{e.classList.toggle(`active`,e.dataset.tag===s)})}async function j(e){if(!c||!o)return;let t=g.value.trim(),n=_.value.trim().replace(/^@/,``).toLowerCase(),r=v.value.trim().toLowerCase(),i=!!(n&&o.authors[n]);C.disabled=!0,C.textContent=`Loading...`;try{for(;u.length<40&&l<c.totalChunks;){let a=await c.fetchChunk(l++);if(e!==f)return;for(let e of a)if(e.m&&e.m.length!==0&&(!s||e.t.includes(s))&&!(t&&e.d!==t)){if(n){if(i){if(e.a.toLowerCase()!==n)continue}else if(!e.a.toLowerCase().includes(n))continue}(!r||e.x.toLowerCase().includes(r))&&u.push(e)}}if(e!==f)return;let p=u.splice(0,40);p.length>0&&(S.insertAdjacentHTML(`beforeend`,p.map(e=>a(e,o.aliases)).join(``)),d+=p.length,window.initFromistoryUI?.());let m=u.length>0||l<c.totalChunks;C.hidden=!m,C.disabled=!1,C.textContent=`Load more`,x.textContent=d===0?`No matching posts found.`:m?`Showing ${d.toLocaleString()} posts (more available)...`:`Showing all ${d.toLocaleString()} matching post(s).`}catch(t){if(e!==f)return;console.error(t),x.textContent=`Error loading search data. Please try again.`,C.hidden=!0}}async function M(e=!0){if(!o)return;let t=++f,n=g.value.trim(),r=_.value.trim().replace(/^@/,``),i=r.toLowerCase(),a=v.value.trim();A(),O(n);let p=!!(s||n&&o.events[n]||i&&o.authors[i]);if(v.disabled=!p,e&&k(n,s,r,p?a:``),S.innerHTML=``,u=[],d=0,l=0,C.hidden=!0,n&&!o.events[n])c=null,x.textContent=`Select a valid event date (e.g. 260729) from the list.`;else if(!s&&!n&&i&&!o.authors[i]){c=null;let e=Object.values(o.authors).filter(e=>e.n.toLowerCase().includes(i)).slice(0,5).map(e=>`@${e.n}`);x.textContent=e.length?`Pick an exact author handle (e.g. ${e.join(`, `)})`:`No author found matching "@${r}".`}else c=D(n,s,r),c?(x.textContent=`Searching...`,await j(t)):x.textContent=`Select a member, event date, or author above to search.`}function N(){window.clearTimeout(p),p=window.setTimeout(()=>M(),180)}async function P(){try{o=await w(`/data/manifest.json`)}catch(e){console.error(e),x.textContent=`Failed to load search index.`;return}h.innerHTML=Object.entries(o.tags).map(([t,n])=>`
          <button
            type="button"
            class="pill"
            data-tag="${e(t)}"
            data-member="${e(t.toLowerCase())}"
          >
            ${e(t)} <span class="pill-count">${n.c.toLocaleString()}</span>
          </button>`).join(``);let t=Object.keys(o.events).sort().reverse().map(e=>{let t=o.events[e].map(e=>e.eng).join(` & `);return{value:e,label:e,sub:t,searchText:`${e} ${t} ${o.events[e].map(e=>e.kor).join(` `)}`.toLowerCase()}}),n=Object.values(o.authors).sort((e,t)=>t.c-e.c).map(e=>({value:e.n,label:e.n,sub:`${e.c.toLocaleString()} posts`,searchText:e.n.toLowerCase()}));T(g,document.getElementById(`date-dropdown`),t,()=>M()),T(_,document.getElementById(`author-dropdown`),n,()=>M());let r=new URLSearchParams(location.search);r.get(`tag`)&&(s=E(r.get(`tag`))),r.get(`date`)&&(g.value=r.get(`date`).trim()),r.get(`author`)&&(_.value=r.get(`author`).trim().replace(/^@/,``)),r.get(`q`)&&(v.value=r.get(`q`)),await M(!1)}h.addEventListener(`click`,e=>{let t=e.target.closest(`.pill`);if(!t)return;let n=t.dataset.tag||``;s=s===n?``:n,M()}),S.addEventListener(`click`,e=>{let t=e.target,n=t.closest(`[data-search-tag]`);if(n){e.preventDefault(),s=n.dataset.searchTag||``,M(),window.scrollTo({top:0,behavior:`smooth`});return}let r=t.closest(`[data-search-author]`);r&&(_.value=r.dataset.searchAuthor||``,M(),window.scrollTo({top:0,behavior:`smooth`}))}),g.addEventListener(`input`,N),_.addEventListener(`input`,N),v.addEventListener(`input`,N),y.addEventListener(`click`,()=>{s=``,g.value=``,_.value=``,v.value=``,M()}),C.addEventListener(`click`,()=>{j(f)}),P();