const palettes: Array<[string, string, string, string, string, string]> = [
  ['#e4eddf', '#c7e2d7', '#43785c', '#be774c', '#1b4939', '#ffd38b'],
  ['#f3e4d0', '#f4cfab', '#b56441', '#a55136', '#603a30', '#fff4c8'],
  ['#dae6ea', '#9ac5d1', '#477d89', '#b07453', '#233f53', '#ffedbd'],
  ['#f6ecd7', '#f8dc9c', '#9ca95f', '#bf7541', '#475638', '#fff6cf'],
  ['#f2e0cf', '#edd3af', '#8e513d', '#a55937', '#543528', '#fff0ce'],
]

const ROOM_SCENES: Record<string, number> = {
  静思自习室: 0,
  求知自习室: 1,
  研读自习室: 2,
  晨光自习室: 3,
  阅览自习室: 4,
}

function interiorSvg(index: number): string {
  const safe = Number.isInteger(index) && index >= 0 && index < palettes.length ? index : 0
  const [wall, sky, leaf, wood, shade, sun] = palettes[safe]
  let svg = '<svg viewBox="0 0 620 270" preserveAspectRatio="xMidYMid slice" aria-hidden="true" xmlns="http://www.w3.org/2000/svg">'
  const rect = (x: number, y: number, w: number, h: number, color: string, radius = 0) => {
    svg += `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${color}" rx="${radius}"/>`
  }
  const path = (d: string, color: string) => {
    svg += `<path d="${d}" fill="${color}"/>`
  }
  const circle = (x: number, y: number, r: number, color: string) => {
    svg += `<circle cx="${x}" cy="${y}" r="${r}" fill="${color}"/>`
  }

  rect(0, 0, 620, 270, wall)
  const flip = safe % 2 === 1
  svg += `<g transform="${flip ? 'translate(620 0) scale(-1 1)' : ''}">`
  rect(165, -4, 388, 187, sky)
  circle(448 - safe * 40, 68, 45, sun)
  path('M165 130Q240 42 338 128Q464 68 553 116V172H165Z', leaf + '55')
  for (let j = 0; j < 22; j += 1) {
    circle(181 + j * 17, 148 + 17 * Math.sin(j * 0.75), 18 + 7 * Math.cos(j), leaf)
  }
  for (let j = 0; j < 5; j += 1) rect(163 + 96 * j, 0, 9, 177, shade)
  rect(165, 81, 386, 5, shade)
  rect(149, 171, 421, 10, wood)

  for (let j = 0; j < 4; j += 1) {
    rect(15, 12 + j * 55, 115, 52, shade)
    for (let k = 0; k < 10; k += 1) {
      const h = 22 + ((k * 7 + j * 9) % 22)
      rect(21 + 10 * k, 61 + j * 55 - h, 8, h, [wall, leaf, wood, sky][(k + j) % 4])
      rect(22 + 10 * k, 53 + j * 55, 6, 2, '#fff8')
    }
    rect(10, 62 + j * 55, 125, 5, wood)
  }

  if (safe === 1 || safe === 4) {
    rect(150, 0, 420, 180, wood)
    for (const x of [164, 300, 436]) {
      rect(x, 12, 119, 148, shade)
      for (let k = 0; k < 3; k += 1) {
        for (let z = 0; z < 12; z += 1) {
          const h = 19 + ((x + z * 13 + k * 3) % 24)
          const y = 57 + k * 48 - h
          rect(x + 4 + z * 9, y, 8, h, [sky, wall, leaf, '#c58e56', '#929778'][Math.floor(x / 2 + z + k) % 5])
          rect(x + 5 + z * 9, y + 6, 6, 2, '#fff6')
        }
        rect(x, 57 + k * 48, 120, 5, wood)
      }
    }
    circle(361, 76, 40, wood)
    circle(361, 76, 35, wall)
    path('M358 49H362V76L379 85L377 89L358 79Z', shade)
  }

  if (safe === 2 || safe === 3) {
    rect(0, 0, 162, 195, wall)
    rect(18, 22, 116, 131, wood)
    rect(24, 28, 104, 119, sky)
    circle(76, 74, 26, sun)
    path('M24 136L63 80L90 116L107 95L128 121V147H24Z', leaf)
    for (let j = 0; j < 6; j += 1) rect(168, 7 + 10 * j, 378, 6, shade + 'bb')
    rect(0, 165, 168, 14, wood)
    rect(0, 179, 168, 38, shade)
  }

  for (const x of [257, 480]) {
    rect(x, 0, 2, 47, shade)
    circle(x, 54, 8, '#fff9db')
    path(`M${x - 28} 52q28-49 56 0Z`, shade)
  }
  for (const x of [176, 385]) {
    rect(x + 12, 232, 7, 40, shade)
    rect(x + 91, 232, 7, 40, shade)
  }
  rect(77, 213, 483, 14, wood, 4)
  rect(86, 227, 464, 6, shade)
  for (const x of [153, 357]) {
    rect(x + 11, 245, 6, 31, shade)
    rect(x + 80, 245, 6, 31, shade)
    rect(x, 187, 98, 68, shade, 22)
    rect(x + 7, 194, 84, 52, leaf, 16)
  }
  rect(283, 203, 48, 10, shade)
  rect(288, 196, 50, 7, '#fff8df')
  rect(278, 188, 53, 8, wood)
  rect(469, 190, 19, 23, '#ffefd4', 4)
  rect(478, 195, 16, 12, '#ffefd4', 4)
  rect(488, 198, 4, 6, wood)

  if (safe === 2) {
    rect(255, 106, 128, 84, shade, 6)
    rect(260, 111, 118, 69, sky)
    rect(306, 188, 22, 22, shade)
    rect(284, 208, 68, 5, shade)
    for (let k = 0; k < 5; k += 1) rect(272, 122 + 9 * k, 36 + ((k * 21) % 55), 4, k % 2 ? leaf : wall)
  }
  for (let j = 0; j < 8; j += 1) {
    svg += `<ellipse cx="566" cy="184" rx="14" ry="${46 + j * 4}" fill="${j % 2 ? leaf : shade}" transform="rotate(${j * 21 - 77} 566 211)"/>`
  }
  path('M534 206H598L589 270H545Z', wood)
  return svg + '</g></svg>'
}

function campusSceneSvg(options: { warm?: boolean; background?: string } = {}): string {
  const warm = options.warm === true
  const background = options.background ?? (warm ? '#f5e6d4' : '#d9eee5')
  let svg = `<svg viewBox="0 0 600 260" preserveAspectRatio="xMidYMid slice" aria-hidden="true" xmlns="http://www.w3.org/2000/svg">`
  svg += `<rect width="600" height="260" fill="${background}"/>`
  svg += `<circle cx="385" cy="92" r="67" fill="${warm ? '#ed8259' : '#fff3be'}"/>`
  const colors = warm
    ? ['#eed6b7', '#dba679', '#8c523e', '#99452d', '#623728']
    : ['#bedbcb', '#94c4ae', '#46816c', '#286150', '#124838']
  svg += `<path fill="${colors[0]}" d="M0 197Q110 40 239 142T600 84V260H0Z"/>`
  svg += `<path fill="${colors[1]}" d="M0 220Q225 102 390 171T600 111V260H0Z"/>`
  for (let i = 0; i < 30; i += 1) {
    svg += `<circle cx="${i * 24}" cy="${193 + 17 * Math.sin(i * 1.8)}" r="27" fill="${colors[2]}"/>`
  }
  svg += `<path fill="${colors[3]}" d="M126 233V120L234 92V62L292 48L349 62V100L493 126V236Z"/>`
  svg += `<path fill="#fff0cf" d="M126 233V120L235 95V233ZM292 50L349 62V100L493 126V236H292Z"/>`
  for (let i = 0; i < 17; i += 1) {
    for (let j = 0; j < 4; j += 1) {
      const x = 135 + i * 21
      svg += `<rect x="${x}" y="${136 + 23 * j}" width="10" height="16" fill="${x > 234 && x < 292 ? '#ffe6b2' : colors[3]}"/>`
    }
  }
  svg += `<circle cx="263" cy="87" r="14" fill="#fff4db"/>`
  svg += `<path d="M263 76V87L271 91" stroke="${colors[4]}" fill="none" stroke-width="3"/>`
  for (let i = 0; i < 15; i += 1) {
    svg += `<ellipse cx="${i < 7 ? 12 + i * 23 : 460 + (i - 7) * 22}" cy="${184 + 26 * Math.cos(i * 5)}" rx="22" ry="${56 + 32 * Math.sin(i * 1.5)}" fill="${colors[(i % 2) + 3]}"/>`
  }
  svg += `<path fill="${colors[4]}" d="M0 220Q140 208 263 240Q428 200 600 220V260H0Z"/>`
  svg += `<path fill="none" stroke="${colors[3]}" stroke-width="3" d="M131 55q8 -2 16 6q4 -10 15 -10M180 35q6 -1 11 4q5 -7 11 -6M411 42q7 0 12 5q4 -6 10 -7"/>`
  return svg + '</svg>'
}

export function loginSceneSvg(): string {
  return interiorSvg(0)
}

export function campusHeroSvg(): string {
  return campusSceneSvg({ warm: false, background: '#e4ecdd' })
}

export function roomSceneSvg(roomName: string): string {
  const index = ROOM_SCENES[roomName]
  return interiorSvg(index === undefined ? 0 : index)
}
