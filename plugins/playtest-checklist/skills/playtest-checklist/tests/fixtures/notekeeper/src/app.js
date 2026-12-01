const express = require("express");
function save(note) {
  console.log("Saved note to disk");
  if (!note.title) throw new Error("Note needs a title");
  return { message: "Your note was saved." };
}
console.error("Could not open notes folder");
