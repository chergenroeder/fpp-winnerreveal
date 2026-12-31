{
const $=i=>document.getElementById(i);
const still=matchMedia("(prefers-reduced-motion:reduce)").matches;
const radio=(n,t)=>`<label class="opt"><input type="radio" name="a" value="${n}">${t}</label>`;
const bars=(rows,me,unit="")=>{const top=unit?5:Math.max(...rows.map(r=>r[1]));return `<div class="bars">${rows.map((r,i)=>`<div class="${me===i?"me":""}"><span>${r[0]}${me===i?" (your pick)":""}</span><span>${unit?r[1].toFixed(1)+unit:r[1]}</span><i style="--w:${r[1]/top*100}%"></i></div>`).join("")}</div>`};
const songs=[["Wizards in Winter",61],["Carol of the Bells",54],["Let It Go",49],["Feliz Navidad",26],["Sleigh Ride",22]];
const parts=[["Mega tree",4.8],["Singing faces",4.5],["Matrix",4.2],["Snowflakes",3.7]];
const REAL=24318;
const again=`<button class="again" type="button" data-again>Start over</button>`;
// Each sample: button name, form, and what a vote shows. done() returns "" when something is missing.
const V=[
 {name:"Guess the lights",miss:"Enter a whole number from 1 to 1,000,000.",
  form:`<h3>Guess the light count</h3><p>How many lights are in this year’s show? The closest guess wins a gift basket.</p><label class="num">Your guess<input name="a" type="text" inputmode="numeric" autocomplete="off" maxlength="9"></label>`,
  done(f){const n=+f.get("a").replace(/[,\s]/g,"");if(!Number.isInteger(n)||n<1||n>1e6)return"";const d=Math.abs(n-REAL),s=x=>x.toLocaleString("en-US");
   return `<h3>Your guess is in!</h3><p>You guessed ${s(n)}. In a real contest, the answer stays hidden until voting closes.</p><div class="big">Real light count<b>${s(REAL)}</b>${d?`You were off by ${s(d)}.`:"Exactly right!"}</div>`}},
 {name:"Favorite song",miss:"Pick a song first.",
  form:`<h3>Your favorite song</h3><p>Which one did you like best?</p><fieldset aria-label="Songs">${songs.map((s,i)=>radio(i,s[0])).join("")}</fieldset>`,
  done(f){if(!f.has("a"))return"";const i=+f.get("a");return `<h3>Thanks for voting!</h3><p>Here’s how it looks so far.</p>`+bars(songs.map((s,j)=>[s[0],s[1]+(i===j)]),i)}},
 {name:"Rate the show",miss:"Rate at least one part.",
  form:`<h3>Rate this year’s display</h3><p>What did you think of each part?</p>${parts.map((p,i)=>`<div class="rate"><span>${p[0]}</span><span class="stars" role="radiogroup" aria-label="${p[0]}">${[5,4,3,2,1].map(n=>`<input type="radio" id="s${i}${n}" name="r${i}" value="${n}" aria-label="${n} star${n>1?"s":""}"><label for="s${i}${n}">★</label>`).join("")}</span></div>`).join("")}`,
  done(f){if(![...f.keys()].length)return"";return `<h3>Thanks for voting!</h3><p>Average ratings, with yours counted.</p>`+bars(parts.map((p,i)=>[p[0],f.has("r"+i)?(p[1]*88+ +f.get("r"+i))/89:p[1]]),-1," ★")}}];
let at=0;const F=$("vote");
function open(i){at=i;F.innerHTML=V[i].form+`<p class="oops" hidden></p><button class="send">${i?"Vote":"Submit"}</button>`;F.scrollTop=0;document.querySelectorAll("[data-i]").forEach(b=>b.setAttribute("aria-pressed",b.dataset.i==i))}
$("pick").innerHTML=V.map((v,i)=>`<button type="button" data-i="${i}">${v.name}</button>`).join("");
$("pick").addEventListener("click",e=>{const b=e.target.closest("button");if(b)open(+b.dataset.i)});
F.addEventListener("submit",e=>{e.preventDefault();if(!F.querySelector(".send"))return;const h=V[at].done(new FormData(F));if(h){window.umami?.track("Sample vote",{kind:V[at].name});F.innerHTML=h+again;F.scrollTop=0}else{const o=F.querySelector(".oops");o.textContent=V[at].miss;o.hidden=false;o.scrollIntoView({block:"nearest"})}});
F.addEventListener("click",e=>{if(e.target.closest("[data-again]"))open(at)});
open(0);
const S=[["list","Your ballots","See every ballot, whether it’s live, and how many entries it has."],
 ["build","Build one","Type your questions, choose a kind for each, and paste in your options."],
 ["rules","Set the rules","Decide what to ask for and how many times someone can enter."],
 ["contest","Share it","Every ballot gets a short link and a QR code that prints sharp at any size."],
 ["results","See results","Charts update as votes come in. Download everything as a spreadsheet file."],
 ["entries","Find the winner","Enter the real number and the guesses are ranked, closest first."],
 ["links","Track links & QR codes","Make a separate link and QR code for each place you share a ballot, such as a social post, an email or a printed sign. You’ll see how many times each one is opened."]];
$("tabs").innerHTML=S.map((t,i)=>`<button type="button" data-t="${i}" data-umami-event="Screen tab" data-umami-event-tab="${t[1]}">${t[1]}</button>`).join("");
function tab(i){$("shot").src=`img/tab-${S[i][0]}.webp`;$("shot").alt=`Show Ballot screen: ${S[i][1]}`;$("cap").textContent=S[i][2];document.querySelectorAll("[data-t]").forEach(b=>b.setAttribute("aria-pressed",b.dataset.t==i))}
$("tabs").addEventListener("click",e=>{const b=e.target.closest("button");if(b)tab(+b.dataset.t)});tab(0);
// The reveal plays by itself the first time it is on screen
if(!still)new IntersectionObserver((x,o)=>{if(x[0].isIntersecting){o.disconnect();$("film").play().catch(()=>{})}},{threshold:.5}).observe($("film"));
let r=7;const rnd=()=>(r=r*16807%2147483647)/2147483647;
$("flakes").innerHTML=Array.from({length:70},()=>`<circle cx="${rnd()*1440|0}" cy="${rnd()*430|0}" r="${(1+rnd()*2.4).toFixed(1)}"/>`).join("");
const col=["#ff3b4e","#3ddc6b","#ffd23f","#4aa8ff"];
const line=(x1,y1,x2,y2,n,k)=>Array.from({length:n},(_,i)=>`<circle cx="${x1+(x2-x1)*i/(n-1)}" cy="${y1+(y2-y1)*i/(n-1)+9}" r="5.5" fill="${col[(i+k)%4]}"/>`).join("");
$("bulbs").innerHTML=line(60,314,190,222,8,0)+line(190,222,320,314,8,3)+line(1080,316,1230,206,9,0)+line(1230,206,1380,316,9,2);
}
