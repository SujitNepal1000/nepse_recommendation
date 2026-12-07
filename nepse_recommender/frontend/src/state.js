/* Global state and tiny formatting helpers (filled in by boot.js once the snapshot is loaded). */
let D,ST,SY,N,SP;const $=s=>document.querySelector(s);
const f=(x,n=1)=>x==null||x!==x?'–':Number(x).toLocaleString('en-US',{minimumFractionDigits:n,maximumFractionDigits:n}),sg=x=>(x>0?'+':'')+f(x,2)+'%',cls=x=>x<0?'dn':'up';
const P={stop:3.5,t:1,band:5,ret:30,atrp:3.4,br:50};
