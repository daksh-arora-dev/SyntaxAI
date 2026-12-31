import type { Asset } from "@/lib/marketing";

// Only guest assets live here. Authenticated uploads continue to use Supabase.
export async function guestMedia(asset?: Asset, file?: Blob) {
  const db = await new Promise<IDBDatabase>((resolve, reject) => {
    const request = indexedDB.open("SyntaxAI Studio media", 1);
    request.onupgradeneeded = () => request.result.createObjectStore("files");
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
  try {
    return await new Promise<{ asset: Asset; file: Blob }[]>((resolve, reject) => {
      const tx = db.transaction("files", file ? "readwrite" : "readonly"),
        store = tx.objectStore("files");
      const query = asset && file ? store.put({ asset, file }, asset.id) : store.getAll();
      tx.oncomplete = () => resolve(file ? [] : (query.result as { asset: Asset; file: Blob }[]));
      tx.onabort = () => reject(tx.error);
    });
  } finally {
    db.close();
  }
}
