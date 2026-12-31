"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const {currentEvents, aggregate, sinceVisit, categories, artistOrder} = require("../app/static/overview.js");

test("artist and album summaries separate open work from all detected findings", () => {
  const base = {artist:"A", format:"FLAC 16/44.1", total:7, status:"Open", findings:["padded","diagnostic"]};
  const stats = aggregate([base, {...base,status:"Accepted"}, {...base,artist:"B",findings:[]},
    {...base,artist:"__proto__",status:"TBD",format:"FLAC 24/96"}]);
  assert.equal(stats.tracks,28);
  assert.equal(stats.attention,1);
  assert.equal(stats.clean,1);
  assert.equal(stats.counts.get("padded"),3);
  assert.deepEqual(stats.formats,[["FLAC 16/44.1",3],["FLAC 24/96",1]]);
  assert.deepEqual(stats.artists.sort(artistOrder["Most open"])[0],{name:"A",total:2,tracks:14,open:1});
  assert.equal(stats.artists.length,3);
  assert.equal(aggregate([]).tracks,0);
});

test("activity uses a stable visit boundary during refreshes and isolates scan errors", t => {
  let last = "8";
  global.localStorage = {getItem:() => last, setItem:(_,value) => {last=value;}};
  t.after(() => {delete global.localStorage;});
  const events = [{id:10,kind:"error",status:"Open"},{id:9,kind:"added",status:"Open"},{id:8,kind:"changed"}];
  assert.deepEqual(sinceVisit(events),events.slice(0,2));
  assert.equal(last,"10");
  assert.equal(sinceVisit(events).length,2);
  assert.equal(sinceVisit([{id:11,kind:"improved"},...events]).length,3);
  assert.deepEqual(events.filter(categories["Needs review"]),[events[1]]);
  assert.deepEqual(events.filter(categories.Errors),[events[0]]);
  assert.deepEqual(events.filter(categories.Added),[events[1]]);
});

test("recent activity does not reopen reviewed albums or double-count old scans", () => {
  const events = [1,2,2].map(album_id => ({album_id, status:"Open", kind:"changed"}));
  const albums = [{id:1, status:"Hold", findings:["lossy"]}, {id:2, status:"Open", findings:["padded"]}];
  const rows = currentEvents(events, albums);
  assert.deepEqual(rows.filter(categories["Needs review"]), [rows[1]]);
});
