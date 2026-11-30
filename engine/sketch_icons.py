"""Hand-drawn 2D ink + watercolor SVG spot illustrations for the sketch-note canvas."""

from __future__ import annotations

# Each icon returns inner SVG markup inside a 0 0 240 200 viewBox.
# Paths use class="ink-stroke" for animated stroke-dashoffset drawing
# and class="wash-fill" for watercolor wash fade-in after ink strokes finish.

ICONS: dict[str, str] = {
    "money_stack": """
      <g class="wash-fill">
        <rect x="26" y="106" width="126" height="22" rx="4" fill="#9DC49D" opacity="0.88"/>
        <rect x="26" y="84" width="126" height="22" rx="4" fill="#A9CEA8" opacity="0.92"/>
        <rect x="26" y="62" width="126" height="22" rx="4" fill="#B9DBB8"/>
        <rect x="74" y="62" width="28" height="66" fill="#E9E0CA" opacity="0.9"/>
        <circle cx="186" cy="96" r="28" fill="#E8B948"/>
        <circle cx="186" cy="96" r="20" fill="#F6D167"/>
      </g>
      <g class="ink-stroke" fill="none" stroke="#2A211B" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round">
        <rect x="26" y="62" width="126" height="22" rx="4"/>
        <rect x="26" y="84" width="126" height="22" rx="4"/>
        <rect x="26" y="106" width="126" height="22" rx="4"/>
        <line x1="74" y1="62" x2="74" y2="128"/>
        <line x1="102" y1="62" x2="102" y2="128"/>
        <circle cx="186" cy="96" r="28"/>
        <circle cx="186" cy="96" r="20" stroke-dasharray="4 4"/>
        <path d="M181 84 v24 M176 88 h11 c5 0 6 8 0 8 h-11 h12 c6 0 7 9 0 9 h-12"/>
      </g>
    """,
    "gold_bar": """
      <g class="wash-fill">
        <polygon points="36,136 62,88 148,88 172,136" fill="#F2C14E"/>
        <polygon points="62,88 148,88 136,104 72,104" fill="#FCE08B"/>
        <polygon points="94,96 116,58 190,58 210,96" fill="#E8B038"/>
        <polygon points="116,58 190,58 178,72 126,72" fill="#FFE8A3"/>
      </g>
      <g class="ink-stroke" fill="none" stroke="#2A211B" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round">
        <polygon points="36,136 62,88 148,88 172,136"/>
        <line x1="62" y1="88" x2="74" y2="104"/>
        <line x1="148" y1="88" x2="136" y2="104"/>
        <line x1="74" y1="104" x2="136" y2="104"/>
        <polygon points="94,96 116,58 190,58 210,96"/>
        <path d="M46 58 l5 -12 l5 12 l12 5 l-12 5 l-5 12 l-5 -12 l-12 -5 z"/>
        <path d="M196 36 l4 -9 l4 9 l9 4 l-9 4 l-4 9 l-4 -9 l-9 -4 z"/>
      </g>
    """,
    "fuel_pump": """
      <g class="wash-fill">
        <rect x="64" y="42" width="90" height="122" rx="10" fill="#E36D53"/>
        <rect x="78" y="56" width="62" height="36" rx="5" fill="#DCECF2"/>
        <rect x="54" y="158" width="110" height="14" rx="4" fill="#6F7A82"/>
        <circle cx="109" cy="126" r="14" fill="#F7D560"/>
      </g>
      <g class="ink-stroke" fill="none" stroke="#2A211B" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round">
        <rect x="64" y="42" width="90" height="122" rx="10"/>
        <rect x="78" y="56" width="62" height="36" rx="5"/>
        <rect x="54" y="158" width="110" height="14" rx="4"/>
        <path d="M154 76 c22 0 26 20 26 42 v24 c0 12 -14 14 -14 0 v-30 l14 -16"/>
        <path d="M90 74 l12 -8 l14 6 l12 -10"/>
        <circle cx="109" cy="126" r="14"/>
      </g>
    """,
    "house": """
      <g class="wash-fill">
        <polygon points="44,92 120,34 196,92" fill="#E57A5C"/>
        <rect x="60" y="92" width="120" height="76" rx="4" fill="#F4DFC2"/>
        <rect x="104" y="118" width="32" height="50" rx="3" fill="#8C6249"/>
        <rect x="72" y="108" width="22" height="22" rx="2" fill="#A9D6E5"/>
        <rect x="146" y="108" width="22" height="22" rx="2" fill="#A9D6E5"/>
      </g>
      <g class="ink-stroke" fill="none" stroke="#2A211B" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round">
        <polygon points="44,92 120,34 196,92"/>
        <polyline points="60,92 60,168 180,168 180,92"/>
        <rect x="104" y="118" width="32" height="50" rx="3"/>
        <rect x="72" y="108" width="22" height="22" rx="2"/>
        <rect x="146" y="108" width="22" height="22" rx="2"/>
        <line x1="36" y1="168" x2="204" y2="168"/>
      </g>
    """,
    "chart_up": """
      <g class="wash-fill">
        <rect x="50" y="118" width="24" height="42" rx="3" fill="#B5D8E6"/>
        <rect x="90" y="96" width="24" height="64" rx="3" fill="#9BC7DA"/>
        <rect x="130" y="70" width="24" height="90" rx="3" fill="#77B1CC"/>
        <rect x="170" y="42" width="24" height="118" rx="3" fill="#F29559"/>
      </g>
      <g class="ink-stroke" fill="none" stroke="#2A211B" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round">
        <polyline points="38,34 38,160 206,160"/>
        <rect x="50" y="118" width="24" height="42" rx="3"/>
        <rect x="90" y="96" width="24" height="64" rx="3"/>
        <rect x="130" y="70" width="24" height="90" rx="3"/>
        <rect x="170" y="42" width="24" height="118" rx="3"/>
        <path d="M48 102 L98 78 L142 56 L186 24"/>
        <polyline points="168,24 186,24 184,42"/>
      </g>
    """,
    "warning_sign": """
      <g class="wash-fill">
        <polygon points="120,32 200,162 40,162" fill="#F6C85F"/>
        <polygon points="120,48 184,152 56,152" fill="#FBE094"/>
      </g>
      <g class="ink-stroke" fill="none" stroke="#2A211B" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round">
        <polygon points="120,32 200,162 40,162"/>
        <line x1="120" y1="76" x2="120" y2="122" stroke-width="6"/>
        <circle cx="120" cy="142" r="4" fill="#2A211B"/>
      </g>
    """,
    "megaphone": """
      <g class="wash-fill">
        <polygon points="62,92 162,48 162,148 62,114" fill="#F28B50"/>
        <rect x="44" y="88" width="22" height="30" rx="5" fill="#5D7B8E"/>
        <path d="M68 116 l12 36 h18 l-10 -34" fill="#4B6678"/>
      </g>
      <g class="ink-stroke" fill="none" stroke="#2A211B" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round">
        <polygon points="62,92 162,48 162,148 62,114"/>
        <rect x="44" y="88" width="20" height="30" rx="5"/>
        <path d="M68 116 l12 36 h18 l-10 -34"/>
        <path d="M180 76 c14 12 14 34 0 46"/>
        <path d="M196 62 c20 20 20 54 0 74"/>
      </g>
    """,
    "shield": """
      <g class="wash-fill">
        <path d="M120 32 L182 54 V104 C182 142 152 164 120 176 C88 164 58 142 58 104 V54 Z" fill="#8CC5D6"/>
        <path d="M120 44 L170 62 V102 C170 132 146 151 120 162 Z" fill="#ABD7E4"/>
      </g>
      <g class="ink-stroke" fill="none" stroke="#2A211B" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round">
        <path d="M120 32 L182 54 V104 C182 142 152 164 120 176 C88 164 58 142 58 104 V54 Z"/>
        <polyline points="92,104 112,124 150,82" stroke-width="5"/>
      </g>
    """,
    "tax_doc": """
      <g class="wash-fill">
        <rect x="56" y="34" width="112" height="136" rx="8" fill="#FFFBF2"/>
        <rect x="74" y="54" width="76" height="16" rx="4" fill="#F6C85F"/>
        <circle cx="164" cy="142" r="24" fill="#A8D8EA"/>
      </g>
      <g class="ink-stroke" fill="none" stroke="#2A211B" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round">
        <rect x="56" y="34" width="112" height="136" rx="8"/>
        <line x1="74" y1="88" x2="148" y2="88"/>
        <line x1="74" y1="108" x2="148" y2="108"/>
        <line x1="74" y1="128" x2="122" y2="128"/>
        <circle cx="164" cy="142" r="24"/>
        <line x1="154" y1="152" x2="174" y2="132"/>
        <circle cx="155" cy="133" r="3"/>
        <circle cx="173" cy="151" r="3"/>
      </g>
    """,
    "lightning": """
      <g class="wash-fill">
        <circle cx="120" cy="100" r="62" fill="#FBE59D"/>
        <polygon points="128,44 78,108 114,108 104,158 162,92 124,92" fill="#F29E38"/>
      </g>
      <g class="ink-stroke" fill="none" stroke="#2A211B" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="120" cy="100" r="62" stroke-dasharray="8 6"/>
        <polygon points="128,44 78,108 114,108 104,158 162,92 124,92"/>
      </g>
    """,
    "cpu_chip": """
      <g class="wash-fill">
        <rect x="64" y="44" width="112" height="112" rx="12" fill="#A7D8E8"/>
        <rect x="86" y="66" width="68" height="68" rx="6" fill="#F28B50"/>
      </g>
      <g class="ink-stroke" fill="none" stroke="#2A211B" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round">
        <rect x="64" y="44" width="112" height="112" rx="12"/>
        <rect x="86" y="66" width="68" height="68" rx="6"/>
        <line x1="92" y1="28" x2="92" y2="44"/><line x1="120" y1="28" x2="120" y2="44"/><line x1="148" y1="28" x2="148" y2="44"/>
        <line x1="92" y1="156" x2="92" y2="172"/><line x1="120" y1="156" x2="120" y2="172"/><line x1="148" y1="156" x2="148" y2="172"/>
        <line x1="48" y1="76" x2="64" y2="76"/><line x1="48" y1="100" x2="64" y2="100"/><line x1="48" y1="124" x2="64" y2="124"/>
        <line x1="176" y1="76" x2="192" y2="76"/><line x1="176" y1="100" x2="192" y2="100"/><line x1="176" y1="124" x2="192" y2="124"/>
      </g>
    """,
}


def get_icon_svg(name: str) -> str:
    return ICONS.get(name, ICONS["chart_up"])
