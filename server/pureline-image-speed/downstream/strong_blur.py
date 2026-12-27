"""Same size-relative blur as before, computed on a small copy of the image.

The previous version blurred twice at full size and sent a lossless PNG. That kept
the GPU container busy for longer than the models did and made blocked images many
times larger than the originals. A blur this wide holds no detail that a small copy
loses. Classification is untouched.
"""
import io,math
from PIL import Image,ImageFilter
from local_image_filter.domain.models import FilterAction,ModuleReport,PipelineStatus
from local_image_filter.image.decode import decode_image
from local_image_filter.image.rewrite import rewrite_image

# Blur radius kept on the small copy. Large enough that enlarging it stays smooth.
SMALL_RADIUS=8.0

def blur(image,configured_radius):
    radius=max(configured_radius,min(image.size)*0.25)
    scale=max(1.0,radius/SMALL_RADIUS)
    small=image.resize((max(1,math.ceil(image.width/scale)),max(1,math.ceil(image.height/scale))),Image.Resampling.BOX)
    small=small.filter(ImageFilter.GaussianBlur(radius=radius/scale))
    return small.resize(image.size,Image.Resampling.BICUBIC),radius

class StrongBlurPipeline:
    def __init__(self,inner,configured_radius=32.0,*,analyze_with_image=None):
        self.analyze_with_image=analyze_with_image
        self.inner=inner;self.configured_radius=float(configured_radius)
    def __getattr__(self,name):return getattr(self.inner,name)
    def filter_bytes(self,content,mime_type,source_url=None):
        image=None
        if self.analyze_with_image is None:
            outcome=self.inner.analyze(content,mime_type,source_url)
        else:
            outcome,image=self.analyze_with_image(self.inner,content,mime_type,source_url)
        action=outcome.decision.action
        if action not in (FilterAction.BLUR,FilterAction.REPLACE):return outcome
        p=self.inner.settings["processing"]
        if image is None:  # A cache hit has no decoded pixels.
            image=decode_image(content,maximum_dimension=int(p["maximum_dimension"]),maximum_total_pixels=int(p["maximum_total_pixels"]),animated_image_mode=str(p.get("animated_image_mode","replace")))
        details={}
        if action==FilterAction.BLUR:
            blurred,radius=blur(image.image,self.configured_radius)
            output=io.BytesIO()
            blurred.save(output,format="JPEG",quality=80)
            data,mime=output.getvalue(),"image/jpeg"
            details=dict(blurRadiusPixels=radius,presentationRevision="size-relative-v2")
        else:
            data,mime=rewrite_image(image.image,image.source_format,action="replace",blur_radius=float(p["blur_radius"]),placeholder_text=str(p["placeholder_text"]),jpeg_quality=int(p["jpeg_quality"]))
        outcome.replacement_bytes=data
        outcome.replacement_mime_type=mime
        outcome.response["pipeline"]["modules"]["imageRewrite"]=ModuleReport(status=PipelineStatus.SUCCESS,details={"outputMimeType":mime,"outputBytes":len(data),**details}).to_dict()
        outcome.response["summary"]["moduleStatuses"]["imageRewrite"]="success"
        return outcome
