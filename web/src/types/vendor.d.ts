declare module "events/events.js" {
  import EventEmitter from "events";
  export { EventEmitter };
  export default EventEmitter;
}

declare module "mammoth/mammoth.browser" {
  export interface ExtractRawTextResult {
    value: string;
    messages: unknown[];
  }

  export function extractRawText(input: {
    arrayBuffer: ArrayBuffer;
  }): Promise<ExtractRawTextResult>;
}
