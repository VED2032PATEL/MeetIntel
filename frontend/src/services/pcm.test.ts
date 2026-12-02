import { readFileSync } from "node:fs";
import vm from "node:vm";
import { expect, test } from "vitest";

test("worklet converts mono samples at the AudioContext rate into bounded PCM16 frames and flushes before pause", () => {
  const frames: { pcm?: Int16Array; control?: string }[] = [];
  class Worklet {
    port = {
      postMessage: (data: (typeof frames)[number]) => frames.push(data),
      onmessage: (_e: { data: string }) => {},
    };
  }
  let processor!: Worklet & { process: (inputs: Float32Array[][]) => boolean };
  vm.runInNewContext(readFileSync("public/pcm-worklet.js", "utf8"), {
    AudioWorkletProcessor: Worklet,
    Int16Array,
    registerProcessor: (
      _name: string,
      ctor: new (o: object) => typeof processor,
    ) => {
      processor = new ctor({ processorOptions: { frameSamples: 4 } });
    },
  });
  processor.process([[new Float32Array([-1, 0, 0.5, 1, 0.2])]]);
  expect(Array.from(frames[0].pcm!)).toEqual([-32768, 0, 16384, 32767]);
  processor.port.onmessage({ data: "pause" });
  expect(frames[1].pcm?.length).toBe(1);
  processor.process([[new Float32Array(100)]]);
  expect(frames).toHaveLength(3);
  processor.port.onmessage({ data: "resume" });
  processor.process([[new Float32Array(4)]]);
  expect(frames.at(-1)?.pcm?.length).toBe(4);
});
