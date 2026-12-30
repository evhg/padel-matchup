"""The fonts for a test that draws. The house font is not in the repository: where HL_HOME does not have it, the font of the app stands in, in a folder that goes away with the test.
A test imports this before the modules that draw (gfx.py reads HL_HOME); a program that the test starts gets HL_HOME with the environment."""
import atexit, os, shutil, tempfile

if not os.path.exists(os.path.join(os.environ.get('HL_HOME') or '/nowhere', 'fonts', 'BarlowCondensed-ExtraBoldItalic.ttf')):
    FOLDER = tempfile.mkdtemp(prefix='fonts-'); atexit.register(shutil.rmtree, FOLDER, True); os.makedirs(f'{FOLDER}/fonts'); os.environ['HL_HOME'] = FOLDER
    INTER = os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../src/lib/og/fonts/Inter-ExtraBold.ttf')
    for w in ('Bold', 'ExtraBold', 'ExtraBoldItalic', 'Medium', 'SemiBold'): os.symlink(INTER, f'{FOLDER}/fonts/BarlowCondensed-{w}.ttf')
