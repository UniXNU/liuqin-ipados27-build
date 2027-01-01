"""Symbol names of the XNU kernel of a build tree, for the archives that must not collide with it."""
import subprocess
from pathlib import Path

OBJ = 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837'


def defined_names(paths, global_only):
    """Defined symbol names of Mach-O files and archives."""
    names = set()
    paths = [str(path) for path in paths]
    for start in range(0, len(paths), 200):
        command = ['xcrun', 'nm', *(['-g'] if global_only else []), '-U', '-j', *paths[start:start + 200]]
        names |= {line.strip() for line in subprocess.check_output(command, text=True).splitlines() if line.startswith('_')}
    return names


def kernel_names(root, global_only=True):
    """Names of the XNU kernel alone: the recorded checkpoint kernel if present, else the objects of this tree's XNU link
    (link.filelist, written by every kernel pass before it links). A kernel linked with the archives of this tree would
    contain their own names, so it is not used."""
    root = Path(root)
    checkpoint = root / 'build/xnu/checkpoints/native-4k-user-abi/kernel.macho'
    if checkpoint.is_file():
        return defined_names([checkpoint], global_only)
    lto = False
    filelist = root / OBJ / 'link.filelist'
    if not filelist.is_file():
        # LTO splits the link into non-LTO objects (nonltolink.filelist) and the
        # merged optimized object/directory justlto.o; there is no link.filelist.
        lto = True
        filelist = root / OBJ / 'nonltolink.filelist'
    if not filelist.is_file():
        raise SystemExit('No XNU symbol names: run a kernel pass first (it writes link.filelist or nonltolink.filelist)')
    # A pass whose compile failed leaves its filelist naming objects it did not produce; the next pass rebuilds them and its
    # link sees them, so only the objects that exist are read here.
    objects = [line.strip() for line in filelist.read_text().splitlines() if line.strip()]
    paths = [path for path in objects if Path(path).is_file()]
    if lto:
        generated = root / OBJ / 'justlto.o'
        if generated.is_dir():
            paths += [str(path) for path in sorted(generated.glob('*.o'))]
        elif generated.is_file():
            paths.append(str(generated))
        if not any(Path(path).is_file() and ('justlto.o' in str(path)) for path in paths):
            raise SystemExit('No LTO kernel object: run a kernel pass that reaches the LTO link first')
    names = defined_names(paths, global_only)
    # The link also exports aliases (all-alias.exp: "_real _alias") that no object defines under that name.
    aliases = root / OBJ / 'all-alias.exp'
    if aliases.is_file():
        names |= {word for line in aliases.read_text().splitlines() for word in line.split() if word.startswith('_')}
    return names
