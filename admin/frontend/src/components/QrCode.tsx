import React, { useMemo } from 'react';
import { buildQrSvgPath, encodeQrMatrix } from '../utils/qrCode';

interface QrCodeProps {
  value: string;
  size?: number;
  label?: string;
  quietZone?: number;
  className?: string;
}

export const QrCode: React.FC<QrCodeProps> = ({
  value,
  size = 184,
  label = 'QR Code',
  quietZone = 4,
  className = '',
}) => {
  const encoded = useMemo(() => {
    const trimmed = value.trim();
    if (!trimmed) return null;
    try {
      const qr = encodeQrMatrix(trimmed);
      return {
        viewBoxSize: qr.size + quietZone * 2,
        path: buildQrSvgPath(qr.modules, quietZone),
        version: qr.version,
      };
    } catch {
      return null;
    }
  }, [value, quietZone]);

  if (!encoded) {
    return (
      <div
        role="img"
        aria-label={label}
        style={{ width: size, height: size }}
        className={`flex items-center justify-center rounded-[4px] border border-[#d9d9dd] bg-white p-3 text-center text-xs text-[#616161] ${className}`}
      >
        QR unavailable — enter setup key manually below.
      </div>
    );
  }

  return (
    <svg
      role="img"
      aria-label={label}
      data-qr-version={encoded.version}
      width={size}
      height={size}
      viewBox={`0 0 ${encoded.viewBoxSize} ${encoded.viewBoxSize}`}
      shapeRendering="crispEdges"
      className={`block bg-white ${className}`}
    >
      <rect width={encoded.viewBoxSize} height={encoded.viewBoxSize} fill="#ffffff" />
      <path d={encoded.path} fill="#000000" />
    </svg>
  );
};
