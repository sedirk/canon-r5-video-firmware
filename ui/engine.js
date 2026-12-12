// SPDX-License-Identifier: GPL-3.0-or-later
// The browser assembles one exact version. Neither the input nor output is sent anywhere.
async function buildImage(input) {
  const {spec:s,segments} = /*__RECIPE__*/;
  function require(ok,message) { if(!ok) throw new Error(message); }
  require(input instanceof Uint8Array && input.byteLength === s.inputBytes,"Expected a 64 MiB main ROM.");
  require(globalThis.crypto && crypto.subtle, "Web Crypto unavailable. Open the local HTML in a current browser.");
  const bytes = new Uint8Array(input);
  const view = new DataView(bytes.buffer);
  async function sha(data) {
    return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",data)),
                      v=>v.toString(16).padStart(2,"0")).join("");
  }
  require([50,46,50,46,49,0].every((v,i)=>bytes[s.versionOffset+i]===v),
          "Expected the original EOS R5 with firmware 2.2.1.");
  let sum=0;
  for(let i=0;i<s.wordCount;i++) sum=(sum+view.getUint32(s.pageSource+i*4,true))>>>0;
  require(sum===s.wordSum,"Firmware signature mismatch.");
  require(s.checks.length===273 && s.edits.length===7,"Invalid recipe.");
  for(const [start,n,digest] of s.checks) {
    require(start>=0 && n>0 && start+n<=bytes.length && await sha(bytes.subarray(start,start+n))===digest,
            "ROM mismatch. Check camera model and firmware.");
  }
  const [prefix,suffix]=segments.map(x=>Uint8Array.from(atob(x), c=>c.charCodeAt(0)));
  require(prefix.length===s.pageStart && s.pageBytes===4096 &&
          prefix.length+s.pageBytes+suffix.length+4===s.imageBytes &&
          await sha(prefix)===s.segmentHashes[0] && await sha(suffix)===s.segmentHashes[1],
          "Damaged extension data.");
  const out=new Uint8Array(s.imageBytes);
  out.set(prefix);
  out.set(bytes.subarray(s.pageSource,s.pageSource+s.pageBytes),s.pageStart);
  out.set(suffix,s.pageStart+s.pageBytes);
  for(const [offset,word] of s.edits) {
    require(offset>=0 && offset+4<=s.pageBytes && /^[0-9a-f]{8}$/.test(word),"Invalid edit.");
    out.set(word.match(/../g).map(h=>parseInt(h,16)),s.pageStart+offset);
  }
  const words=new DataView(out.buffer);
  let xor=0;
  for(let i=0;i<out.length-4;i+=4) xor^=words.getUint32(i,true);
  words.setUint32(out.length-4,xor,true);
  require(await sha(out)===s.sha256,"Final SHA-256 mismatch. No download.");
  return out;
}
