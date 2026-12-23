import { useState } from "react";

export interface SourceInfo { page: number; bbox: number[]; confidence: number | null; ocr_text: string; your_correction: string | null; status: string; history: { available: boolean; note: string } }

/** UNVERIFIED and NOT MOUNTED anywhere. Draws the field's box over the page image the parent supplies.
 *  bbox units must match imageWidth/imageHeight (pixels of the rendered page). */
export default function SourceViewer({ src, imageUrl, imageWidth, imageHeight }: { src: SourceInfo; imageUrl: string; imageWidth: number; imageHeight: number }) {
  const [open, setOpen] = useState(true);
  const [x0, y0, x1, y1] = src.bbox;
  return (
    <section aria-label="Source of this value" className="card flex flex-col gap-2">
      <button className="btn btn-ghost w-fit" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide source" : "Show source"}</button>
      {open && (<>
        <div className="relative max-w-full overflow-auto">
          <img src={imageUrl} alt={`Page ${src.page} of the original document`} width={imageWidth} height={imageHeight} />
          <div aria-hidden style={{ position: "absolute", left: x0, top: y0, width: x1 - x0, height: y1 - y0, outline: "3px solid #d97706", background: "rgba(217,119,6,.15)" }} />
        </div>
        <dl className="text-sm">
          <dt>Printed text read by OCR</dt><dd>{src.ocr_text}</dd>
          <dt>OCR confidence</dt><dd>{src.confidence == null ? "not recorded" : `${Math.round(src.confidence * 100)}%`}</dd>
          <dt>Your correction</dt><dd>{src.your_correction ?? "none"}</dd>
          <dt>Status</dt><dd>{src.status}</dd>
        </dl>
        {!src.history.available && <p className="text-sm text-[var(--muted)]">{src.history.note}</p>}
      </>)}
    </section>
  );
}
