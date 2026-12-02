export interface Draft {
  id: string;
  mime: string;
  created: number;
  session?: string;
}
let database: Promise<IDBDatabase> | undefined;
function open() {
  return (database ??= new Promise((resolve, reject) => {
    const req = indexedDB.open("meetintel-audio", 1);
    req.onupgradeneeded = () => {
      req.result.createObjectStore("drafts", { keyPath: "id" });
      req.result.createObjectStore("audio");
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  }));
}
async function run<T>(
  name: string,
  mode: IDBTransactionMode,
  call: (s: IDBObjectStore) => IDBRequest<T>,
) {
  const db = await open();
  return new Promise<T>((resolve, reject) => {
    const tx = db.transaction(name, mode);
    const req = call(tx.objectStore(name));
    tx.oncomplete = () => resolve(req.result);
    tx.onabort = tx.onerror = () => reject(tx.error || req.error);
  });
}
const range = (id: string) =>
  IDBKeyRange.bound([id, 0], [id, Number.MAX_SAFE_INTEGER]);
export const drafts = () =>
  run<Draft[]>("drafts", "readonly", (s) => s.getAll());
export const remember = (d: Draft) =>
  run("drafts", "readwrite", (s) => s.put(d));
export const append = (id: string, seq: number, b: Blob) =>
  run("audio", "readwrite", (s) => s.put(b, [id, seq]));
export const parts = (id: string) =>
  run<Blob[]>("audio", "readonly", (s) => s.getAll(range(id)));
export async function discard(id: string) {
  const db = await open();
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction(["drafts", "audio"], "readwrite");
    tx.objectStore("drafts").delete(id);
    tx.objectStore("audio").delete(range(id));
    tx.oncomplete = () => resolve();
    tx.onabort = () => reject(tx.error);
  });
}
