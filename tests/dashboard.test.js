"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const {albumParams, landing, scopeIds, destination, selectAlbums, searchLink, csv, detail, row} = require("../app/static/app.js");

const base = {artist:"Test", album:"A", total:9, affected:8, findings:["lossy"], status:"Open",
  priority:3, format:"FLAC 16/44.1", notes:"check master", scanned:"2026-12-01T00:00:00Z"};
const albums = [
  base,
  {...base, album:"B", affected:1, findings:["integrity"], priority:1},
  {...base, album:"C", affected:9, status:"Hold"},
  {...base, album:"D", affected:9, findings:["lossy", "diagnostic"], format:"FLAC 24/96"},
  {...base, album:"E", affected:0, findings:[], priority:7, status:"Resolved"},
  {...base, album:"F", affected:1, findings:["error"], priority:7},
];
const choose = filters => selectAlbums(albums, {queue:"Open", q:"", codes:[], ...filters}).map(a => a.album);

test("worst first ranks priority before affected share, keeping held and resolved out", () => {
  assert.deepEqual(choose({}), ["B", "D", "A", "F"]);
  assert.deepEqual(choose({queue:"Reviewed"}), ["C", "E"]);
  assert.deepEqual(choose({queue:"Scan errors"}), ["F"]);
  assert.deepEqual(choose({queue:"All", sort:"album"}), ["A","B","C","D","E","F"]);
});

test("omitted queue means All while unknown queue labels use Open", () => {
  assert.deepEqual(selectAlbums(albums, {}), selectAlbums(albums, {queue:"All"}));
  for (const queue of ["Unknown", "constructor", "toString", null]) {
    assert.deepEqual(choose({queue}), choose({queue:"Open"}));
  }
});

test("finding filters combine with search, format, status, and sort", () => {
  const codes = ["diagnostic","lossy"];
  assert.deepEqual(choose({codes,mode:"all"}), ["D"]);
  assert.deepEqual(choose({codes,mode:"any",sort:"album"}), ["A","D"]);
  assert.deepEqual(choose({q:"TEST master",format:"FLAC 24/96"}), ["D"]);
  assert.deepEqual(choose({q:"No such release"}), []);
  assert.deepEqual(choose({queue:"All",status:"Hold"}), ["C"]);
});

test("Tidarr link encodes the artist and album in a single route component", () => {
  const album = {artist:"A/B & C", album:"Élan? #1"};
  assert.equal(searchLink("http://localhost:8484/search/{query}", album),
    "http://localhost:8484/search/A%2FB%20%26%20C%20%C3%89lan%3F%20%231");
  assert.equal(searchLink("javascript:alert({query})", album), "");
  assert.equal(searchLink("http://localhost/", album), "");
});

test("untrusted metadata and raw analysis stay inert in table and detail views", () => {
  const a = {...base, album:"<img src=x>", notes:"</textarea><script>",
    tracks:[{title:"<script>", findings:[], evidence:{message:"<img>",cnn:{abstained:true}}}]};
  const html = row(a,"",false) + detail(a);
  for (const value of [a.album, a.notes, a.tracks[0].title, a.tracks[0].evidence.message]) {
    assert.equal(html.includes(value), false);
  }
  assert.ok(html.includes("&lt;img src=x&gt;"));
  assert.ok(html.includes("&lt;/textarea&gt;&lt;script&gt;"));
  assert.ok(html.includes("&lt;img&gt;"));
  assert.match(html, /Abstained/);
  assert.match(html, /aria-expanded="false"/);
});

test("filtered CSV escapes formulas and embedded quotes", () => {
  const output = csv([{...base, artist:'  =SUM(3,4)', album:'A "quote"'}]);
  assert.match(output, /"'  =SUM\(3,4\)"/);
  assert.match(output, /"A ""quote"""/);
  assert.equal(output.split("\r\n").length,2);
});

test("all finding and review badges have keyboard-accessible explanations", () => {
  const codes = ["integrity","partial_ar","lossy","padded","upsampled","diagnostic","uncertain","error"];
  for (const status of ["Open","Accepted","Hold","TBD","Resolved"]) {
    const html = row({...base, findings:codes, status},"",false);
    assert.equal(html.match(/tabindex="0" aria-description="[^"]{40,}"/g).length,9);
    assert.ok(html.includes("badge review-" + status.toLowerCase()));
  }
  const html = detail({...base, history:[base], tracks:[{findings:codes}]});
  assert.equal(html.match(/aria-description=/g).length,10);
  assert.doesNotMatch(row({...base,status:"<img>",findings:["<svg>"]},"",false), /<img>|<svg>/);
});

test("a waiting transfer preserves the review and explains automatic retry", () => {
  const html = row({...base,job:"waiting",retry_at:1234567890,status:"Accepted"},"",false);
  assert.match(html,/Waiting for files/);
  assert.match(html,/next check is scheduled/);
  assert.match(html,/disabled>Waiting/);
  assert.match(html,/review-accepted/);
  assert.doesNotMatch(html,/Scan error/);
});

test("page buttons respect both ends and single-page results", () => {
  const buttons = ["first","prev","next","last"];
  assert.deepEqual(buttons.map(b => destination(b,3,60)), [1,2,4,60]);
  assert.deepEqual(buttons.map(b => destination(b,1,1)), [1,1,1,1]);
  assert.equal(destination("next",60,60),60);
});

test("page entry clamps to the filtered range and ignores invalid numbers", () => {
  for (const [input, expected] of [["03",3],["0",1],["99",5],["",2],["3.5",2],["3a",2]]) {
    assert.equal(destination(input,2,5),expected);
  }
});

test("root opens Overview unless a default is selected, existing bookmarks stay intact", () => {
  const views = [{default:true, query:{queue:"Reviewed", artist:"Admiral & Co"}}];
  assert.equal(landing(new URLSearchParams(), []), "overview");
  assert.deepEqual(landing(new URLSearchParams(), views), views[0].query);
  assert.equal(landing(new URLSearchParams("queue=Open&page=3"), views), "albums");
  assert.equal(landing(new URLSearchParams("tab=overview"), views), "overview");
});

test("artist filtering uses an exact match and saved links preserve combined filters", () => {
  const artist = "One + Two & Co";
  const filters = {artist, codes:["lossy","diagnostic"], queue:"All", sort:"scanned", mode:"all", q:"D"};
  const rows = [{...albums[3],artist}, {...albums[3],artist:artist+" Live"}];
  assert.deepEqual(selectAlbums(rows,filters),[rows[0]]);
  const params = new URLSearchParams(albumParams(filters).toString());
  assert.deepEqual(params.getAll("code"),filters.codes);
  for (const key of ["artist","mode","sort","queue","q"]) assert.equal(params.get(key),filters[key]);
  assert.equal(params.get("page"),"1");
  assert.match(row(rows[0],"",false),/class="choose" aria-label="Select One \+ Two &amp; Co — D"/);
});

test("bulk selections can span pages and exclude IDs outside the current filter", () => {
  const rows = Array.from({length:65},(_,id)=>({id}));
  const chosen = new Set([2,31,64,101]);
  assert.deepEqual(scopeIds(rows,chosen),[2,31,64]);
  assert.deepEqual(scopeIds(rows.slice(30,60),chosen),[31]);
});
