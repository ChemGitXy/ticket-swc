/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{vue,js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        gala: {
          crimson: '#C82814',
          crimsonDark: '#9E1D0E',
          vermilion: '#DE4522',
          amber: '#D97724',
          gold: '#E5B45B',
          goldSoft: '#F6E6C2',
          paper: '#FAF4EB',
          paperWarm: '#F4E8D6',
          ink: '#261714',
          inkMuted: '#6E564C',
          border: '#E5D3BC',
        },
      },
      fontFamily: {
        sans: [
          '"PingFang SC"',
          '"Hiragino Sans GB"',
          '"Noto Sans SC"',
          '"Microsoft YaHei"',
          'system-ui',
          'sans-serif',
        ],
        serif: [
          '"Songti SC"',
          '"STSong"',
          '"Noto Serif SC"',
          '"SimSun"',
          'serif',
        ],
        mono: [
          '"JetBrains Mono"',
          '"SFMono-Regular"',
          'Consolas',
          '"Liberation Mono"',
          'monospace',
        ],
      },
      boxShadow: {
        ticket: '0 14px 36px -12px rgba(72, 24, 12, 0.16), 0 2px 8px -2px rgba(72, 24, 12, 0.08)',
        panel: '0 4px 18px -4px rgba(38, 23, 20, 0.07)',
      },
    },
  },
  plugins: [],
}
