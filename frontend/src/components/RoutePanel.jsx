/**
 * RoutePanel.jsx
 * ---------------
 * Streamlined, uncluttered Rescue Triage & Routing right sidebar.
 * Features:
 *   - Compact 4-metric overview strip
 *   - Clean Rescue Dispatch card (Base picker + Generate Route + optional settings)
 *   - Simple search + class filter + layer toggles
 *   - Spacious 5-column sortable Priority Table (ID | Class | Prio | Time | Stop)
 */

import React, { useState, useMemo } from 'react';

const DAMAGE_COLORS = {
  'no-damage': '#27ae60',
  'minor-damage': '#d4ac0d',
  'major-damage': '#d35400',
  'destroyed': '#c0392b',
};

export default function RoutePanel({
  darkMode = false,
  buildings = [],
  selectedBuilding,
  onSelectBuilding,
  rescueBase,
  isSelectingBase,
  onToggleSelectBase,
  onGenerateRoute,
  isRouting = false,
  routingMessage = '',
  refreshCache = false,
  onToggleRefreshCache,
  routePlan = null,
  showDamageLayers,
  onToggleDamageLayers,
  showRescueRoutes,
  onToggleRescueRoutes,
  damageFilter,
  onChangeDamageFilter,
  onlyManualReview,
  onToggleManualReview,
  numTeams,
  onChangeNumTeams,
  maxStops,
  onChangeMaxStops,
}) {
  const [searchTerm, setSearchTerm] = useState('');
  const [showOptions, setShowOptions] = useState(false);
  const [sortCol, setSortCol] = useState('priority_score');
  const [sortAsc, setSortAsc] = useState(false);

  const surface = darkMode ? '#0D2238' : '#FFFFFF';
  const subtle = darkMode ? '#112A45' : '#F7F9FA';
  const borderCol = darkMode ? '#19354F' : '#E1E7EC';
  const textPrimary = darkMode ? '#EFF2F4' : '#1E252B';
  const textMuted = darkMode ? '#9CB2C5' : '#5D7285';
  const selectedRowBg = darkMode ? '#163754' : '#E8F3FC';

  const allProperties = useMemo(() => {
    return (buildings || []).filter((f) => f && f.properties).map((f) => ({ ...f.properties }));
  }, [buildings]);

  const stats = useMemo(() => {
    let destroyed = 0;
    let major = 0;
    let reviewCount = 0;
    allProperties.forEach((p) => {
      if (p.damage_class === 'destroyed') destroyed++;
      if (p.damage_class === 'major-damage') major++;
      if (p.needs_manual_review === true || p.needs_manual_review === 'true') reviewCount++;
    });
    return { total: allProperties.length, destroyed, major, reviewCount };
  }, [allProperties]);

  const displayedRows = useMemo(() => {
    let rows = [...allProperties];
    if (damageFilter !== 'ALL') rows = rows.filter((p) => p.damage_class === damageFilter);
    if (onlyManualReview) {
      rows = rows.filter((p) => p.needs_manual_review === true || p.needs_manual_review === 'true');
    }
    if (searchTerm.trim()) {
      const q = searchTerm.toLowerCase();
      rows = rows.filter(
        (p) =>
          (p.building_id || '').toLowerCase().includes(q) ||
          (p.damage_class || '').toLowerCase().includes(q)
      );
    }

    rows.sort((a, b) => {
      let va = a[sortCol];
      let vb = b[sortCol];
      if (sortCol === 'visit_order' || sortCol === 'travel_time_minutes') {
        va = va != null ? Number(va) : 999999;
        vb = vb != null ? Number(vb) : 999999;
      } else if (typeof va === 'string' || typeof vb === 'string') {
        return sortAsc
          ? String(va || '').localeCompare(String(vb || ''))
          : String(vb || '').localeCompare(String(va || ''));
      } else {
        va = Number(va ?? -1);
        vb = Number(vb ?? -1);
      }
      return sortAsc ? va - vb : vb - va;
    });
    return rows;
  }, [allProperties, damageFilter, onlyManualReview, searchTerm, sortCol, sortAsc]);

  const handleSort = (col) => {
    if (sortCol === col) {
      setSortAsc(!sortAsc);
    } else {
      setSortCol(col);
      setSortAsc(col === 'visit_order' || col === 'travel_time_minutes' || col === 'building_id');
    }
  };
  const sortArrow = (col) => (sortCol === col ? (sortAsc ? ' ▲' : ' ▼') : '');

  const inputStyle = {
    backgroundColor: subtle,
    color: textPrimary,
    border: `1px solid ${borderCol}`,
    borderRadius: 6,
    padding: '6px 8px',
    fontSize: 12,
    fontFamily: 'Poppins, sans-serif',
  };

  return (
    <div
      style={{
        width: 360,
        minWidth: 320,
        backgroundColor: surface,
        color: textPrimary,
        display: 'flex',
        flexDirection: 'column',
        border: `1px solid ${borderCol}`,
        borderRadius: 6,
        height: '100%',
        overflow: 'hidden',
      }}
    >
      {/* Header + 4 Clean Metrics */}
      <div style={{ padding: '14px 16px', borderBottom: `1px solid ${borderCol}` }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
          <h3 style={{ margin: 0, fontSize: 15, fontWeight: 600, color: textPrimary }}>
            Rescue Triage
          </h3>
          <div style={{ display: 'flex', gap: 10, fontSize: 11, color: textMuted }}>
            <label style={{ display: 'flex', alignItems: 'center', gap: 4, cursor: 'pointer' }}>
              <input type="checkbox" checked={showDamageLayers} onChange={onToggleDamageLayers} />
              Polygons
            </label>
          </div>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 8 }}>
          <StatPill label="Total" value={stats.total} color={textPrimary} bg={subtle} muted={textMuted} />
          <StatPill label="Destroyed" value={stats.destroyed} color={DAMAGE_COLORS.destroyed} bg={subtle} muted={textMuted} />
          <StatPill label="Major" value={stats.major} color={DAMAGE_COLORS['major-damage']} bg={subtle} muted={textMuted} />
          <StatPill label="Review" value={stats.reviewCount} color="#0C7FDA" bg={subtle} muted={textMuted} />
        </div>
      </div>

      {/* Simple Search & Filter */}
      <div style={{ padding: '10px 16px', borderBottom: `1px solid ${borderCol}`, display: 'flex', gap: 8, alignItems: 'center' }}>
        <input
          type="text"
          placeholder="Search building..."
          value={searchTerm}
          onChange={(e) => setSearchTerm(e.target.value)}
          style={{ ...inputStyle, flex: 1, minWidth: 80 }}
        />
        <select value={damageFilter} onChange={(e) => onChangeDamageFilter(e.target.value)} style={inputStyle}>
          <option value="ALL">All</option>
          <option value="destroyed">Destroyed</option>
          <option value="major-damage">Major</option>
          <option value="minor-damage">Minor</option>
          <option value="no-damage">Intact</option>
        </select>
      </div>

      {/* 3-Column Priority Table */}
      <div style={{ flex: 1, overflowY: 'auto' }}>
        <table style={{ width: '100%', tableLayout: 'fixed', borderCollapse: 'collapse', fontSize: 12 }}>
          <thead>
            <tr style={{ position: 'sticky', top: 0, backgroundColor: subtle, borderBottom: `1px solid ${borderCol}`, zIndex: 2 }}>
              <th style={{ ...thStyle(textMuted), width: '34%', paddingLeft: 14 }} onClick={() => handleSort('building_id')}>ID{sortArrow('building_id')}</th>
              <th style={{ ...thStyle(textMuted), width: '36%' }} onClick={() => handleSort('damage_class')}>Class{sortArrow('damage_class')}</th>
              <th style={{ ...thStyle(textMuted), width: '30%', textAlign: 'right', paddingRight: 14 }} onClick={() => handleSort('priority_score')}>Priority{sortArrow('priority_score')}</th>
            </tr>
          </thead>
          <tbody>
            {displayedRows.length === 0 ? (
              <tr>
                <td colSpan={3} style={{ textAlign: 'center', padding: 24, color: textMuted }}>
                  No buildings match filters.
                </td>
              </tr>
            ) : (
              displayedRows.map((p) => {
                const isSelected = selectedBuilding && selectedBuilding.building_id === p.building_id;
                const color = DAMAGE_COLORS[p.damage_class] || textMuted;
                const review = p.needs_manual_review === true || p.needs_manual_review === 'true';

                return (
                  <tr
                    key={p.building_id}
                    onClick={() => onSelectBuilding && onSelectBuilding(p)}
                    style={{
                      backgroundColor: isSelected ? selectedRowBg : 'transparent',
                      borderBottom: `1px solid ${borderCol}`,
                      cursor: 'pointer',
                    }}
                  >
                    <td style={{ padding: '9px 8px 9px 14px', fontWeight: 600, color: textPrimary }}>
                      {p.building_id.replace('bldg_', '#')}
                      {review && <span title="Needs Manual Review" style={{ color: '#0C7FDA', marginLeft: 4 }}>•</span>}
                    </td>
                    <td style={{ padding: '9px 6px', color, fontWeight: 600, textTransform: 'capitalize' }}>
                      {(p.damage_class || '').replace('-damage', '').replace('no-damage', 'intact')}
                    </td>
                    <td style={{ padding: '9px 14px 9px 6px', color: '#0C7FDA', fontWeight: 600, textAlign: 'right' }}>
                      {p.priority_score != null ? Number(p.priority_score).toFixed(2) : '—'}
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function StatPill({ label, value, color, bg, muted }) {
  return (
    <div style={{ backgroundColor: bg, borderRadius: 6, padding: '6px 4px', textAlign: 'center' }}>
      <div style={{ fontSize: 14, fontWeight: 600, color }}>{value}</div>
      <div style={{ fontSize: 10, color: muted }}>{label}</div>
    </div>
  );
}

function thStyle(color) {
  return {
    padding: '8px 8px',
    textAlign: 'left',
    fontSize: 11,
    color,
    fontWeight: 600,
    cursor: 'pointer',
    userSelect: 'none',
    whiteSpace: 'nowrap',
  };
}
