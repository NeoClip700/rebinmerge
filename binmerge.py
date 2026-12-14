#!/usr/bin/env python3
#
#  binmerge
#
#  Takes a cue sheet with multiple binary track files and merges them together,
#  generating a corrected cue sheet in the process.
#
#  Copyright (C) 2024 Chris Putnam
#
#  This program is free software; you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation; either version 2 of the License, or
#  (at your option) any later version.
#
#  This program is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License along
#  with this program; if not, write to the Free Software Foundation, Inc.,
#  51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
#
#
#  Please report any bugs on GitHub: https://github.com/putnam/binmerge
#
#
import argparse, re, os, sys, textwrap, traceback
from typing import Literal, TypedDict
VERBOSE = False
VERSION_STRING = "1.0.3"
TypeTrack = Literal["AUDIO", "CDG", "MODE1/2048", "MODE1/2352", "MODE2/2336", "MODE2/2352", "CDI/2336", "CDI/2352"]
sectorSize = 2352
class Index(TypedDict):
  id: str
  stamp: str
  fileOffset: int

def print_license():
  print(textwrap.dedent(f"""
    binmerge {VERSION_STRING}
    Copyright (C) 2024 Chris Putnam

    This program is free software; you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation; either version 2 of the License, or
    (at your option) any later version.

    This program is distributed in the hope that it will be useful,
    but WITHOUT ANY WARRANTY; without even the implied warranty of
    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
    GNU General Public License for more details.

    You should have received a copy of the GNU General Public License along
    with this program; if not, write to the Free Software Foundation, Inc.,
    51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.

    Source code available at: https://github.com/putnam/binmerge
  """))

def dbg(s: str):
  if VERBOSE:
    print(f"[DEBUG]\t{s}")

def err(s: str):
  print(f"[ERROR]\t{s}")

def inf(s: str):
  print(f"[INFO]\t{s}")

class Bin:
  def __init__(self, path: str):
    self.path = path
    self.tracks: list[Track] = []
    self.size = os.path.getsize(self.path)

class Cue:
  def __init__(self, cuePath: str):
    self.cue = open(cuePath, "r")
    self.directory = os.path.dirname(cuePath)
    self.files: list[Bin] = []
  
  def readCue(self):
    currentFile: Bin | None = None
    currentTrack: Track | None = None
    for line in self.cue:
      match line[:5]:
        case "FILE ":
          reg = re.search(r"\"(.+?)\"", line)
          assert reg is not None
          path = os.path.join(self.directory, reg.group(1))
          if not os.access(path, os.F_OK | os.R_OK):
            err(f"Bin file not found, or is not readable: {path}")
            raise BinFilesMissingException
          else:
            currentFile = Bin(path)
            self.files.append(currentFile)
        case "TRACK":
          sec = line.split(" ")
          if currentFile is not None:
            currentTrack = Track(int(sec[1]), sec[2]) #type:ignore
            currentFile.tracks.append(currentTrack)
        case "INDEX":
          sec = line.split(" ")
          if currentTrack is not None:
            currentTrack.indexes.append({"id": sec[1], "stamp": sec[2], "fileOffset": cuestamp_to_sectors(sec[2])})
    if VERBOSE:
      for f in self.files:
        dbg("-- File --")
        dbg(f"Path: {f.path}")
        dbg(f"Size: {f.size}")
        dbg("Tracks:")
        for t in f.tracks:
          dbg("\t-- Track --")
          dbg(f"\tTrack number: {t.trackNum}")
          dbg(f"\tType: {t.trackType}")
          if t.sectors: 
            dbg(f"\tSectors: {t.sectors}")
          dbg(f"\tIndexes: {repr(t.indexes)}")
    return self.files

class Track:
  def __init__(self, trackNum: int, trackType: TypeTrack):
    global sectorSize
    self.trackNum = trackNum
    self.indexes: list[Index] = []
    self.trackType = trackType
    self.sectors = 0
    if sectorSize == 2352:
      match self.trackType:
        case "CDG": sectorSize = 2448
        case "MODE2/2336" | "CDI/2336": sectorSize = 2336
        case "MODE1/2048": sectorSize = 2048
        case _: pass
      if sectorSize != 2352:
        dbg(f"Track type \"{self.trackType}\" detected; sector size changed to {sectorSize}")

class ZeroBinFilesException(Exception):
  pass

class BinFilesMissingException(Exception):
  pass

def sect_to_stamp(sectorCount: int):
  # 75 sectors per second
  minutes = sectorCount / 4500
  seconds = (sectorCount % 4500) / 75
  fields = sectorCount % 75
  return f"{minutes:02d}:{seconds:02d}:{fields:02d}"

def stamp_to_sect(stamp: str):
  # 75 sectors per second
  m = re.match(r"(\d+):(\d+):(\d+)", stamp)
  minutes = int(m.group(1))
  seconds = int(m.group(2))
  fields = int(m.group(3))
  return fields + (seconds * 75) + (minutes * 60 * 75)

# Generates track filename based on redump naming convention
# (Note: prefix should NEVER contain a path; this function deals only in filenames)
def track_filename(prefix: str, track_num: int, track_count: int):
  # Redump is strangely inconsistent in their datfiles and cuesheets when it
  # comes to track numbers. The naming convention currently seems to be:
  # If there is exactly one track: "" (nothing)
  # If there are less than 10 tracks: "Track 1", "Track 2", etc.
  # If there are more than 10 tracks: "Track 01", "Track 02", etc.
  #
  # It'd be nice if it were consistently %02d!
  #
  # TODO: Migrate everything to pathlib
  if track_count == 1:
    return f"{prefix}.bin"
  if track_count > 9:
    return f"{prefix} (Track {track_num:02d}).bin"
  return f"{prefix} (Track {track_num}).bin"

# Generates a 'merged' cuesheet, that is, one bin file with tracks indexed within.
def gen_merged_cuesheet(basename: str, files: list[File]):
  cuesheet: str = f"FILE \"{basename}.bin\" BINARY\n"
  # One sector is (BLOCKSIZE) bytes
  sector_pos: int = 0
  for f in files:
    for t in f.tracks:
      cuesheet += f"  TRACK {t.num:02d} {t.track_type}\n"
      for i in t.indexes:
        cuesheet += f"    INDEX {i["id"]:02d} {sectors_to_cuestamp(sector_pos + i["file_offset"])}\n"
    sector_pos += f.size / Track.globalBlocksize
  return cuesheet

# Generates a 'split' cuesheet, that is, with one bin file for every track.
def gen_split_cuesheet(basename: str, merged_file: File):
  cuesheet = ""
  for t in merged_file.tracks:
    track_fn = track_filename(basename, t.num, len(merged_file.tracks))
    cuesheet += f"FILE \"{track_fn}\" BINARY\n"
    cuesheet += f"  TRACK {t.num:02d} {t.track_type}\n"
    for i in t.indexes:
      sector_pos = i["file_offset"] - t.indexes[0]["file_offset"]
      cuesheet += f"    INDEX {i["id"]:02d} {sectors_to_cuestamp(sector_pos)}\n"
  return cuesheet

# Merges files together to new file `merged_filename`, in listed order.
def merge_files(merged_filename: str, files: list[File]):
  if os.path.exists(merged_filename):
    err(f"Target merged bin path already exists: {merged_filename}")
    return False

  # cat is actually a bit faster, but this is multi-platform and no special-casing
  chunksize = 1024 * 1024
  with open(merged_filename, "wb") as outfile:
    for f in files:
      with open(f.filename, "rb") as infile:
        while True:
          chunk = infile.read(chunksize)
          if not chunk:
            break
          outfile.write(chunk)
  return True

# Writes each track in a File to a new file
def split_files(new_basename: str, merged_file: File, outdir: str):
  with open(merged_file.filename, "rb") as infile:
    # Check all tracks for potential file-clobbering first before writing anything
    for t in merged_file.tracks:
      out_basename = track_filename(new_basename, t.num, len(merged_file.tracks))
      out_path = os.path.join(outdir, out_basename)
      if os.path.exists(out_path):
        err(f"Target bin path already exists: {out_path}")
        return False

    for t in merged_file.tracks:
      chunksize = 1024 * 1024 # Why?
      out_basename = track_filename(new_basename, t.num, len(merged_file.tracks))
      out_path = os.path.join(outdir, out_basename)
      tracksize = t.sectors * Track.globalBlocksize
      written = 0
      with open(out_path, "wb") as outfile:
        dbg(f"Writing bin file: {out_path}")
        while True:
          if chunksize + written > tracksize:
            chunksize = tracksize - written
          chunk = infile.read(chunksize)
          outfile.write(chunk)
          written += chunksize
          if written == tracksize:
            break
  return True

def main():
  parser = argparse.ArgumentParser(description="Using a cuesheet, merges numerous bin files into a single bin file and produces a new cuesheet with corrected offsets. Works great with Redump. Supports all block modes, but only binary track types.")
  parser.add_argument("cuefile", help="path to current cue file (bin files are expected in the same dir)")
  parser.add_argument("basename", help="name (without extension) for your new bin/cue files; will be placed in the same dir as input unless --outdir is specified")

  # argparse is bad. make -l work like -h (no args required)
  class licenseAction(argparse._StoreTrueAction):
    def __call__(self, parser, namespace, values, option_string=None):
      print_license()
      parser.exit()
  parser.add_argument("-l", "--license", default=False, help="prints license info and exits", action=licenseAction)
  parser.add_argument("-v", "--verbose", action="store_true", help="print more verbose messages")
  parser.add_argument("-s", "--split", help="reverses operation, splitting merged files back to individual tracks", required=False, action="store_true")
  parser.add_argument("-o", "--outdir", default=False, help="output directory. defaults to the same directory as source cue. directory will be created (recursively) if needed.")

  args = parser.parse_args()

  if args.verbose:
    global VERBOSE
    VERBOSE = True

  # Resolve relative paths and cwd
  cuefile = os.path.abspath(args.cuefile)

  if not os.path.exists(cuefile):
    err(f"Cue file does not exist: {cuefile}")
    return False

  if not os.access(cuefile, os.R_OK):
    err(f"Cue file is not readable: {cuefile}")
    return False

  if args.outdir:
    outdir: str = os.path.abspath(args.outdir)
    inf(f"Output directory: {outdir}")
    if not os.path.exists(outdir):
      try:
        inf("Output directory did not exist; creating it.")
        os.makedirs(outdir)
      except:
        err("Could not create output directory (permissions?)")
        traceback.print_exc()
        return False
  else:
    outdir: str = os.path.dirname(cuefile)
    inf(f"Output directory: {outdir}")

  if not (os.path.exists(outdir) or os.path.isdir(outdir)):
    err(f"Output directory does not exist or is not a directory: {outdir}")
    return False

  if not os.access(outdir, os.W_OK):
    err(f"Output directory is not writable: {outdir}")
    return False

  inf(f"Opening cue: {cuefile}")
  try:
    cue_map = read_cue_file(cuefile)
  except BinFilesMissingException:
    err("One or more bin files were missing on disk. Aborting.")
    return False
  except ZeroBinFilesException:
    err("Unable to parse any bin files in the cuesheet. Is it empty?")
    return False
  except Exception:
    err("Error parsing cuesheet. Is it valid?")
    traceback.print_exc()
    return False

  if args.split:
    cuesheet = gen_split_cuesheet(args.basename, cue_map[0])
  else:
    cuesheet = gen_merged_cuesheet(args.basename, cue_map)

  if not os.path.exists(outdir):
    err("Output dir does not exist")
    return False

  new_cue_fn = os.path.join(outdir, f"{args.basename}.cue")
  if os.path.exists(new_cue_fn):
    err(f"Output cue file already exists. Quitting. Path: {new_cue_fn}")
    return False

  if args.split:
    inf("Splitting files...")
    if split_files(args.basename, cue_map[0], outdir):
      inf(f"Wrote {len(cue_map[0].tracks)} bin files")
    else:
      err("Unable to split bin files.")
      return False
  else:
    inf(f"Merging {len(cue_map)} tracks...")
    out_path = os.path.join(outdir, f"{args.basename}.bin")
    if merge_files(out_path, cue_map):
      inf(f"Wrote {out_path}")
    else:
      err("Unable to merge bin files.")
      return False

  with open(new_cue_fn, "w", newline="\r\n") as f:
    f.write(cuesheet)
  inf(f"Wrote new cue: {new_cue_fn}")

  return True

if not main():
  sys.exit(1)
