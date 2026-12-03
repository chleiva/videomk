// A QR code drawn as one SVG path from lib/qr.ts (R443): no image file, no outside service, crisp at any size. Always dark modules on a white card with the 4-module quiet zone
// the standard asks for, in dark mode too (a QR code on a dark background does not scan).
import { useMemo } from "react";
import { qrMatrix, qrPath } from "../lib/qr";

export default function QrCode({ text, label, className = "qr" }: { text: string; label: string; className?: string }) {
  const { d, size } = useMemo(() => qrPath(qrMatrix(text)), [text]);
  return (
    <svg className={className} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={label} shapeRendering="crispEdges" data-qr={text}>
      <rect width={size} height={size} fill="white" />
      <path d={d} fill="black" />
    </svg>
  );
}
