export class YaquenError extends Error {
  status: number;
  code: string;
  detail: unknown;
}
export interface LicencePayload { lid: string; eng: string; plan: string; sub: string; iat: number; exp: number; dev?: string }
export function verifyLicence(token: string, publicKeyB64: string, opts?: { now?: number; device?: string }): Promise<LicencePayload>;
export interface FileResult { data: Uint8Array; report: any; type: string | null }
export type ReceiptItem =
  | { type: "text"; text: string; size?: number; align?: "start" | "center" | "end"; bold?: boolean }
  | { type: "pair"; label: string; value: string; size?: number; bold?: boolean }
  | { type: "rule" }
  | { type: "feed"; dots?: number }
  | { type: "qr"; data: string };
export interface Receipt {
  items: ReceiptItem[];
  width?: number;
  direction?: "rtl" | "ltr" | "auto";
  digits?: "keep" | "latin" | "arabic" | "persian";
  output?: "escpos" | "zpl" | "png" | "cp864";
  lang?: string;
  zatca?: { seller: string; vat_number: string; timestamp: string; total: string; vat_total: string };
}
export class Client {
  constructor(o: { baseUrl: string; licenceKey?: string; session?: string; onWake?: (s: "waking" | "ready") => void; fetchImpl?: typeof fetch });
  session?: string;
  wake(o?: { tries?: number; delayMs?: number }): Promise<boolean>;
  startTrial(email: string, lang?: string): Promise<{ challenge: string }>;
  verifyCode(challenge: string, code: string, device: string): Promise<string>;
  mirrorOffice(file: Blob | Uint8Array, o?: { scope?: "auto" | "all"; lang?: string }): Promise<FileResult>;
  remediatePdf(file: Blob | Uint8Array, o?: { output?: "pdf" | "docx" | "epub"; title?: string; alt?: Record<string, string> }): Promise<FileResult>;
  checkPdf(file: Blob | Uint8Array): Promise<{ passed: string[]; failed: string[]; verapdf: string }>;
  maskText(text: string, kinds?: string[]): Promise<{ text: string; counts: Record<string, number>; vault: string }>;
  unmaskText(text: string, vault: string): Promise<{ text: string }>;
  maskFile(file: Blob | Uint8Array): Promise<{ data: Uint8Array; vault: string; counts: Record<string, number>; name: string; type: string }>;
  renderReceipt(r: Receipt): Promise<FileResult>;
  activate(device: string): Promise<{ token: string; device: string; exp: number }>;
}
export const escpos: { INIT: Uint8Array; CUT: Uint8Array; concat(...p: Uint8Array[]): Uint8Array; chunks(b: Uint8Array, size?: number): Uint8Array[] };
