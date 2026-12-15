from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class ObjectDict:
    """Unified structure of a single recognized object

    Attributes:
        class_name: class
        confidence: confidence
        bbox: [x, y, w, h]
        polygon: polygon vertices [[x,y],...]
        mask_rle: run-length encoded mask (optional)
        holes: list of inner hole rings [[[x,y],...], ...]; polygon is the outer ring
    """
    class_name: str
    confidence: float
    bbox: List[float]
    polygon: List[List[float]] = field(default_factory=list)
    mask_rle: Optional[str] = None
    holes: List[List[List[float]]] = field(default_factory=list)


class BaseSegmenter:
    """Base class of segmenters; all adapters must implement predict"""

    def __init__(self, weights_path: Optional[str] = None, conf: float = 0.3):
        self.weights_path = weights_path
        self.conf = conf

    def load(self) -> None:
        """Load model weights (implemented by subclasses as needed)"""
        return None

    @property
    def fallback_mode(self) -> bool:
        """Subclasses may override: whether this is a degraded/mock inference"""
        return False

    @property
    def engine(self) -> str:
        """Inference engine identifier"""
        return self.__class__.__name__

    def predict(self, image_path: str) -> List[ObjectDict]:
        """Run inference on a single image

        Args:
            image_path: absolute image path

        Returns:
            list of ObjectDict
        """
        raise NotImplementedError
