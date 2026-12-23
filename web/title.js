// Nome que aparece na tela: sem o jargão do vídeo. O nome salvo não muda.
const BRACKETS = /\s*[([（【][^)\]）】]*[)\]）】]/g;
const JARGON = /\b(official (music )?video|official audio|music video|music clip|clipe oficial|v[ií]deo oficial|lyric video|(vers[aã]o )?completa( em portugu[eê]s)?( br(asil)?)?|em portugu[eê]s( br(asil)?)?|pt-br)(?![\wÀ-ÿ])/gi;

export const artistName = (channel) => channel?.replace(/ Official.*$/, "") ?? "";

export function shortTitle(title, channel) {
  let clean = title.replace(BRACKETS, "").replace(JARGON, "").replace(/\s{2,}/g, " ").replace(/^[\s\-–|]+|[\s\-–|]+$/g, "");
  const artist = artistName(channel).toLowerCase();
  // "Artista - Música" quando o artista já aparece ao lado
  const [first, ...rest] = clean.split(/ [-–] /);
  if (rest.length && first.toLowerCase() === artist) clean = rest.join(" - ");
  return clean || title;
}
