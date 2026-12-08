"""Validate affine render transforms without trying to invert collapsed rigs."""
import math


def transform_has_inverse(transform):
    """Panda's isSingular() itself attempts an inverse and logs on zero scale.

    Imported weapon-hiding keys legitimately collapse joints. Test the matrix
    determinant directly before exposing their meshes to the PBR renderer.
    """
    if not transform.hasMat():
        return False
    matrix = transform.getMat()
    if not all(math.isfinite(matrix.getCell(row, column))
               for row in range(4) for column in range(4)):
        return False
    determinant = matrix.getUpper3().determinant()
    return math.isfinite(determinant) and abs(determinant) > 1e-12
