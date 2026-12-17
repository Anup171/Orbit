/**
 * TopHeader.jsx
 * -------------
 * Clean flat white (or navy in dark theme) top header bar with mobile drawer
 * trigger on the left and message icon + circular user avatar on the right.
 */

import React from 'react';

export default function TopHeader({
  darkMode = false,
  onOpenMobileMenu,
  onSelectMessages,
  unreadCount = 0,
}) {
  const bg = darkMode ? '#0D2238' : '#FFFFFF';
  const borderCol = darkMode ? '#19354F' : '#E1E7EC';
  const iconColor = darkMode ? '#EFF2F4' : '#5D7285';

  return (
    <header
      style={{
        height: 60,
        minHeight: 60,
        backgroundColor: bg,
        borderBottom: `1px solid ${borderCol}`,
        padding: '0 24px',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
        <button
          type="button"
          className="mobile-menu-btn"
          onClick={onOpenMobileMenu}
          aria-label="Open navigation menu"
          style={{
            display: 'none',
            background: 'transparent',
            border: `1px solid ${borderCol}`,
            borderRadius: 6,
            padding: '6px 10px',
            color: iconColor,
            cursor: 'pointer',
            fontSize: 16,
          }}
        >
          ☰
        </button>
      </div>

      <div />
    </header>
  );
}
