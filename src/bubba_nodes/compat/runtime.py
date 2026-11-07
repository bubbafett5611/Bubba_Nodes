from __future__ import annotations


def metadata_enabled():
    from comfy.cli_args import args

    return not args.disable_metadata


def pillow_call(func, *args):
    import node_helpers

    return node_helpers.pillow(func, *args)


def intermediate_dtype():
    from comfy import model_management

    return model_management.intermediate_dtype()


def intermediate_device():
    from comfy import model_management

    return model_management.intermediate_device()
