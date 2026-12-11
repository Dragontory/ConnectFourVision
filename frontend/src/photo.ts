/** A photo ready to send to the backend. */
export interface LoadedPhoto {
  dataUrl: string; // JPEG data URL, upright, at most MAX_SIDE pixels on its longer side
  width: number;
  height: number;
  name: string;
  synthetic: boolean; // the computer-generated sample, not a real photo
}

/** Larger photos are scaled down: plenty for 42 holes, and quick to send. */
export const MAX_SIDE = 1600;

/**
 * Decode an image file in the browser, turn it upright (phone photos often
 * store their rotation separately, as EXIF data) and re-encode it as a JPEG.
 * The photo never leaves this computer: it goes only to the local backend.
 */
export async function loadPhoto(file: Blob, name: string, synthetic = false): Promise<LoadedPhoto> {
  let bitmap: ImageBitmap;
  try {
    bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
  } catch {
    throw new Error(
      "This browser can't open that file. Use a JPEG or PNG photo. " +
        "(iPhone photos in HEIC format: export or share them as JPEG first.)",
    );
  }
  const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height));
  const width = Math.round(bitmap.width * scale);
  const height = Math.round(bitmap.height * scale);
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext("2d");
  if (!context) throw new Error("This browser can't prepare the photo (no canvas support).");
  context.drawImage(bitmap, 0, 0, width, height);
  bitmap.close();
  return { dataUrl: canvas.toDataURL("image/jpeg", 0.92), width, height, name, synthetic };
}
