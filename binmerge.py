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
import argparse, os, sys, textwrap, traceback, warnings
from typing import Literal, TypedDict, overload
VERBOSE = False
VERSION_STRING = "1.0.3"
TypeTrack = Literal["AUDIO", "CDG", "MODE1/2048", "MODE1/2352", "MODE2/2336", "MODE2/2352", "CDI/2336", "CDI/2352"]
sectorSize = 2352

# TODO: Move common/repeated methods to an inheritable class.

class ZeroBinFilesException(Exception):
  pass

class BinFilesMissingException(Exception):
  pass

class BinFilesMissingWarning(UserWarning):
  pass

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

class Index(TypedDict):
  stamp: str
  fileOffset: int

class Track:
  """ TODO: Concat single/multi fetch and delete methods into one of each.
            Remove length return from get, and make a private method to return the length of indexes.
            Fix how path is handled, it can currently be any string.
            Make variables private.
            Assuming the above has been completed, remove all data length conversion methods and add a method to retrieve a track's sectors, with various options for converting to different length forms."""
  def __init__(self, trackType: TypeTrack):
    global sectorSize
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
  
  @classmethod
  def sect_to_stamp(cls, sectorCount: int):
    # 75 sectors per second
    return f"{sectorCount // 4500:02d}:{(sectorCount % 4500) // 75:02d}:{sectorCount % 75:02d}"

  @classmethod
  def stamp_to_sect(cls, stamp: str):
    # 75 sectors per second
    sec = stamp.split(":")
    return int(sec[2]) + (int(sec[1]) * 75) + (int(sec[0]) * 4500)

  @classmethod
  def sect_to_byte(cls, sectorCount: int):
    return sectorCount * sectorSize

  @classmethod
  def byte_to_sect(cls, byteCount: int):
    return (byteCount // sectorSize) + (1 if (byteCount % sectorSize) else 0)

  @classmethod
  def stamp_to_byte(cls, stamp: str):
    sectorCount = cls.stamp_to_sect(stamp)
    return cls.sect_to_byte(sectorCount)

  @classmethod
  def byte_to_stamp(cls, byteCount: int):
    sectorCount = cls.byte_to_sect(byteCount)
    return cls.sect_to_stamp(sectorCount)
    
  def append(self, indexline: Index):
    self.indexes.append(indexline)

  def appends(self, indexes: list[Index]):
    self.indexes += indexes

  def remove(self, indexline: Index):
    self.indexes.remove(indexline)

  def removes(self, indexes: list[Index]):
    self.indexes = [ind for ind in self.indexes if ind not in indexes]

  @overload
  def get(self) -> tuple[int, list[Index]]: ...

  @overload
  def get(self, i: int) -> Index: ...

  def get(self, i: int | None = None) :
    if i is not None:
      return self.indexes[i]
    return (len(self.indexes), self.indexes)

  def find(self, indexline: Index):
    return self.indexes.index(indexline)

class Bin:
  """ TODO: Concat single/multi fetch and delete methods into one of each.
            Remove length return from get, and make a private method to return the length of tracks. Also need to make an private method to return the length of all tracks' indexes.
            Fix how path is handled, it can currently be any string.
            Make variables private."""
  def __init__(self, path: str):
    self.path = path
    self.filename = os.path.basename(self.path)
    self.tracks: list[Track] = []
    self.size = os.path.getsize(self.path)
  
  def append(self, tracksect: Track):
    self.tracks.append(tracksect)
  
  def appends(self, tracks: list[Track]):
    self.tracks += tracks

  def remove(self, tracksect: Track):
    self.tracks.remove(tracksect)

  def removes(self, tracks: list[Track]):
    self.tracks = [trk for trk in self.tracks if trk not in tracks]

  @overload
  def get(self) -> tuple[int, list[Track]]: ...

  @overload
  def get(self, i: int) -> Track: ...

  def get(self, i: int | None = None):
    if i is not None:
      return self.tracks[i]
    return (len(self.tracks), self.tracks)

  def find(self, tracksect: Track):
    return self.tracks.index(tracksect)

class Cue:
  """ TODO: Concat single/multi fetch and delete methods into one of each.
            Merge the functionality of get[0] and lines into count. (This will break many things!)
            Make variables private."""
  def __init__(self):
    self.files: list[Bin] = []
  
  def readCue(self, cuePath: str):
    cue = open(cuePath, "r")
    currentFile: Bin | None = None
    currentTrack: Track | None = None
    for line in cue:
      line = line.lstrip().replace("\n", "")
      match line[:5]:
        case "FILE ":
          name = " ".join(line.split(" ")[1:-1])[1:-1]
          path = os.path.join(os.path.dirname(cuePath), name)
          if not os.access(path, os.F_OK | os.R_OK):
            warnings.warn(f"Bin file not found, or is not readable: {path}", BinFilesMissingWarning)
            return False
          else:
            currentFile = Bin(path)
            self.append(currentFile)
          continue
        case "TRACK":
          sec = line.split(" ")
          if currentFile is not None:
            currentTrack = Track(sec[2]) #type:ignore
            currentFile.append(currentTrack)
          continue
        case "INDEX":
          sec = line.split(" ")
          if currentTrack is not None:
            currentTrack.append({"stamp": sec[2], "fileOffset": Track.stamp_to_sect(sec[2])})
          continue
        case _: pass
    for b in self.get()[1]:
      binget = b.get()
      fsect = os.path.getsize(b.path) // sectorSize
      if binget[0] == 1:
        b.get(0).sectors = fsect
      else:
        for i, t in enumerate(binget[1]):
          while i < binget[0] - 1 :
            t.sectors = Track.stamp_to_sect(binget[1][i+1].get(0)["stamp"]) - Track.stamp_to_sect(t.get(0)["stamp"])
          t.sectors = fsect - Track.stamp_to_sect(t.get(0)["stamp"])
    if VERBOSE: # FIXME
      return True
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
    return True

  def genCue(self):
    cue = ""
    tracks = 1
    for b in self.get()[1]:
      cue += f"FILE \"{os.path.basename(b.path)}\" BINARY\n"
      for t in b.get()[1]:
        cue += f"  TRACK {tracks:02d} {t.trackType}\n"
        for x, i in enumerate(t.get()[1]):
          cue += f"    INDEX {"01" if t.trackType != "AUDIO" else f"{x:02d}"} {i["stamp"]}\n"
        tracks += 1
    return cue

  def append(self, binfile: Bin):
    self.files.append(binfile)

  def appends(self, bins: list[Bin]):
    self.files += bins
  
  def remove(self, binfile: Bin):
    self.files.remove(binfile)

  def removes(self, bins: list[Bin]):
    self.files = [fil for fil in self.files if fil not in bins]

  @overload
  def get(self) -> tuple[int, list[Bin]]: ...

  @overload
  def get(self, i: int) -> Bin: ...
  
  def get(self, i: int | None = None):
    if i is not None:
      return self.files[i]
    return (len(self.files), self.files)

  def find(self, binfile: Bin):
    return self.files.index(binfile)

  def lines(self):
    total = 0
    for b in self.files:
      for t in b.tracks:
        total += t.get()[0]
      total += b.get()[0]
    total += self.get()[0]
    return total
  
  def count(self, what: type[Bin] | type[Track] | type[Index] ):
    count = 0
    match what:
      case _ if what is Bin:
        return self.get()[0]
      case _ if what is Track:
        for b in self.get()[1]:
          count += b.get()[0]
        return count
      case _ if what is Index:
        for b in self.get()[1]:
          for t in b.get()[1]:
            count += t.get()[0]
        return count
      case _:
        return count

@overload
def trackFilename(name: str, binfile: Bin, tracksect: Track, /) -> str: ...

@overload
def trackFilename(name: str, trackCount: int, trackNum: int, /) -> str: ...

# Generates track filename based on redump naming convention
# (Note: prefix should NEVER contain a path; this function deals only in filenames)
def trackFilename(name: str, a: Bin | int, b: Track | int, /):
  """ TODO: Migrate everything to pathlib
            Create a case where a bin file could be split or merged into a number of files not equal to the number of tracks. Ie. a bin with 20 tracks split into four files of 5 tracks."""
  if isinstance(a, Bin) and isinstance(b, Track):
    trackCount = a.get()[0]
    trackNum = a.find(b)
  else:
    trackCount = a
    trackNum = 1
  match trackCount:
    case 1:
      return f"{name}.bin"
    case i if i > 9: #type:ignore
      return f"{name} (Track {trackNum:02d}).bin"
    case _:
      return f"{name} (Track {trackNum}).bin"

# Generates a 'merged' cuesheet, that is, one bin file with tracks indexed within.
def gen_merged_cuesheet(name: str, oldcue: Cue):
  newcue = Cue()
  newbin = Bin(os.path.join(os.getcwd(), name))
  for b in oldcue.get()[1]:
    for t in b.get()[1]:
      newbin.append(t)
  newcue.append(newbin)
  return newcue

# Generates a 'split' cuesheet, that is, with one bin file for every track.
def gen_split_cuesheet(name: str, oldcue: Cue):
  # TODO: Change newbin trackFilename call to account for the possibility of multiple bin files with multiple tracks.
  newcue = Cue()
  for b in oldcue.get()[1]:
    for t in b.get()[1]:
      newbin = Bin(trackFilename(name, oldcue.count(Track), oldcue.count(Bin)))
      newbin.append(t)
      newcue.append(newbin)
  return newcue

# Merges files together to new file `merged_filename`, in listed order.
def merge_files(name: str, cue: Cue):
  """if os.path.exists(name):
    err(f"Target merged bin path already exists: {name}")
    return False"""

  chunksize = 16384 * 16384 # NOTE: This was originally 1MiB (1024 * 1024). I'm unsure if this really matters, it may have 11 years ago, but now I don't believe anyone is going to be running this on a machine with less than 4GiB of RAM. 256MiB should prove to be much quicker overall.
  with open(name, "wb") as outfile:
    for b in cue.get()[1]:
      with open(b.path, "rb") as infile:
        while True:
          chunk = infile.read(chunksize)
          if not chunk:
            break
          outfile.write(chunk)
  return True

# Writes each track in a File to a new file
def split_files(name: str, cue: Cue):
  """with open(merged_file.filename, "rb") as infile:
    # Check all tracks for potential file-clobbering first before writing anything
    # I'm not gonna do that ;-;
    for t in merged_file.tracks:
      out_basename = track_filename(new_basename, t.num, len(merged_file.tracks))
      out_path = os.path.join(outdir, out_basename)
      if os.path.exists(out_path):
        err(f"Target bin path already exists: {out_path}")
        return False"""

  for b in cue.get()[1]:
    with open(b.path, "rb") as infile:
      for t in b.get()[1]:
        with open(name, "wb") as outfile: # FIXME: This won't work, name needs to change every track. Change only after proper path handling has been implemented
          outfile.write(infile.read(Track.sect_to_byte(t.sectors)))
  return True

"""def main():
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
  sys.exit(1)"""
