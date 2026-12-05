"""GridGuard AI training utilities.

This package holds reusable pieces extracted from the historical Colab
training script. The original notebook and script are kept verbatim under
``ml/training/notebooks`` and ``ml/training/scripts``; they remain the
canonical record of the published model experiments.

No model architecture, feature engineering, split strategy, threshold or
evaluation methodology is changed by this package. The helpers mirror the
logic in the training script so future experiments can import them instead of
copying cells.
"""

__all__ = ["__version__"]

__version__ = "0.1.0"
