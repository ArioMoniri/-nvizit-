/**
 * #444: the orb (public/favicon.svg, owner decision 156) inline, as a data: icon. Chrome shows no favicon
 * fetched from an origin whose certificate it does not trust (the pod's self-signed https), but an inline
 * icon needs no fetch; the CSP allows data: images. Kept in step with public/favicon.svg by a unit test.
 */
export const FAVICON_SVG = "<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 74 74\"><g><defs><linearGradient id=\"o-base\" x1=\"0.12\" y1=\"0.08\" x2=\"0.88\" y2=\"0.92\"><stop offset=\"0\" stop-color=\"#A8EBDD\"></stop><stop offset=\"0.4\" stop-color=\"#8EC5FF\"></stop><stop offset=\"0.7\" stop-color=\"#B9A8F4\"></stop><stop offset=\"1\" stop-color=\"#F4BCD8\"></stop></linearGradient><radialGradient id=\"o-pearl\" cx=\"0.36\" cy=\"0.32\" r=\"0.42\"><stop offset=\"0\" stop-color=\"#F8F6FF\" stop-opacity=\"0.9\"></stop><stop offset=\"0.72\" stop-color=\"#F8F6FF\" stop-opacity=\"0\"></stop></radialGradient></defs><circle cx=\"37\" cy=\"37\" r=\"37\" fill=\"url(#o-base)\"></circle><circle cx=\"37\" cy=\"37\" r=\"37\" fill=\"url(#o-pearl)\"></circle><circle cx=\"37\" cy=\"37\" r=\"36.25\" fill=\"none\" stroke=\"#FFFFFF\" stroke-opacity=\"0.75\" stroke-width=\"1.5\"></circle></g></svg>";
export const FAVICON_DATA_URL = `data:image/svg+xml,${encodeURIComponent(FAVICON_SVG)}`;
