import {it,expect} from "vitest";
import {readEvents} from "./events";
it("preserves Hindi and rupee amounts across byte boundaries and ignores duplicates and heartbeats",async()=>{
 const frame='id: m:1\r\nevent: text_delta\r\ndata: {"text":"₹900 हाँ"}\r\n\r\n';
 const bytes=new TextEncoder().encode(": heartbeat\n\n"+frame+frame);
 const values:unknown[]=[];
 await readEvents(new ReadableStream({start(controller){for(const b of bytes)controller.enqueue(Uint8Array.of(b));controller.close()}}),f=>values.push(f.data));
 expect(values).toEqual([{text:"₹900 हाँ"}]);
})
