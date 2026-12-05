import { readFileSync,statSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { fileURLToPath } from 'node:url';
const names=['sarela-hero.webp','sarela-credit.webp','sarela-purpose.webp','blog-deudas.webp','blog-gastos.webp'];
const seen=new Set();
for(const name of names){
 const file=fileURLToPath(new URL('../public/images/'+name,import.meta.url));
 let bytes;try{bytes=readFileSync(file);}catch{throw new Error('Missing landing asset: '+name+'. Extract the approved landing image bundle into frontend before building.');}
 if(bytes.subarray(0,4).toString()!=='RIFF'||bytes.subarray(8,12).toString()!=='WEBP')throw new Error('Invalid WebP: '+name);
 if(statSync(file).size>180000)throw new Error('Oversized landing image: '+name);
 const hash=createHash('sha256').update(bytes).digest('hex');if(seen.has(hash))throw new Error('Duplicate landing image: '+name);seen.add(hash);
}
console.log('PASS: five unique optimized landing WebP images');
