from unittest.mock import patch
import tempfile
from pathlib import Path
import translate as t
from PIL import Image,ImageFont,ImageDraw

with tempfile.TemporaryDirectory() as folder,patch.object(t,'CUSTOM',Path(folder)/'terms.json'):
    sample=Image.new('RGB',(640,80),'white')
    ImageDraw.Draw(sample).text((12,10),'Show changes in the active project',fill='black',font=ImageFont.truetype('segoeui.ttf',29))
    lines=t.asyncio.run(t.read_image(sample))
    assert lines==['Show changes in the active project'],lines
    result=t.translate(lines)
    assert 'изменен' in result[0].lower(),result
    assert t.translate(['Settings','Текст','https://example.com'])==['Настройки','Текст','https://example.com']
    t.CUSTOM.write_text('{"settings":"Параметры"}',encoding='utf8')
    assert t.translate(['Settings'])==['Параметры']
    print(lines,result)
