import React from 'react';

interface BrandMarkProps {
  className?: string;
  inverted?: boolean;
}

export const BrandMark: React.FC<BrandMarkProps> = ({ className = 'w-7 h-7', inverted = false }) => {
  const primary = inverted ? '#ffffff' : '#17171c';
  const secondary = inverted ? '#edfce9' : '#003c33';
  const accent = '#ff7759';

  return (
    <svg
      viewBox="0 0 28 28"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden="true"
    >
      {/* Top horizontal bar */}
      <rect x="2.5" y="2.25" width="13.5" height="5.5" rx="2.75" fill={primary} />
      {/* Diagonal stroke */}
      <line
        x1="22.25"
        y1="5"
        x2="5.75"
        y2="23"
        stroke={secondary}
        strokeWidth="5.5"
        strokeLinecap="round"
      />
      {/* Bottom horizontal coral pill */}
      <rect x="12" y="20.25" width="13.5" height="5.5" rx="2.75" fill={accent} />
    </svg>
  );
};
