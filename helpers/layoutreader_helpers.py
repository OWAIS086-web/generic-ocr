"""
LayoutReader helper functions.
Ported from: https://github.com/ppaanngggg/layoutreader/blob/main/v3/helpers.py

Used to convert OCR bounding boxes into LayoutLMv3 inputs and parse
the model's output logits back into a reading-order permutation.
"""

from __future__ import annotations
from typing import List, Tuple
import torch


MAX_LEN = 512          # LayoutLMv3 max sequence length


def boxes2inputs(boxes: List[List[int]]) -> dict:
    """
    Convert a list of normalised [x1,y1,x2,y2] boxes (0-1000 scale)
    into the raw dict that prepare_inputs() expects.
    """
    # Truncate to model maximum
    boxes = boxes[:MAX_LEN - 2]   # reserve 2 tokens for [CLS] / [SEP]

    # Dummy input_ids: use token id 0 for every box
    input_ids = [0] + [6] * len(boxes) + [2]   # BOS … EOS (LayoutLMv3 style)

    # Bounding boxes for special tokens: full-page box
    bbox = (
        [[0, 0, 0, 0]]                         # [CLS]
        + boxes
        + [[1000, 1000, 1000, 1000]]            # [SEP]
    )

    attention_mask = [1] * len(input_ids)

    return {
        "input_ids": input_ids,
        "bbox": bbox,
        "attention_mask": attention_mask,
    }


def prepare_inputs(inputs: dict, model) -> dict:
    """
    Convert raw lists to tensors and move them to whatever device the
    model is on.
    """
    device = next(model.parameters()).device

    return {
        "input_ids":      torch.tensor([inputs["input_ids"]], dtype=torch.long).to(device),
        "bbox":           torch.tensor([inputs["bbox"]], dtype=torch.long).to(device),
        "attention_mask": torch.tensor([inputs["attention_mask"]], dtype=torch.long).to(device),
    }


def parse_logits(logits: torch.Tensor, length: int) -> List[int]:
    """
    Convert model output logits into a reading-order list.

    logits shape: (seq_len, num_labels)
    Returns a list `order` of length `length` where order[i] is the
    reading-order rank of the i-th input box.
    """
    # logits covers [CLS] token + sequence + [SEP]; drop both special tokens
    # shape: (length, num_labels)
    seq_logits = logits[1: length + 1]

    # Each position predicts which original box comes next;
    # take argmax across label dimension → predicted next-box indices
    predicted = seq_logits.argmax(dim=-1).tolist()   # list of length `length`

    # Build reading order: position in output → original box index
    # We want: order[box_idx] = reading_rank
    order = [0] * length
    for rank, box_idx in enumerate(predicted):
        if box_idx < length:
            order[box_idx] = rank

    return order
