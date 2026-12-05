"""Dense autoencoder definition used by the historical ETT experiment."""

from tensorflow.keras.layers import Dense, Input
from tensorflow.keras.models import Model


def build_dense_autoencoder(input_dim):
    """Return the compact 128-32-8 dense autoencoder.

    Architecture is intentionally identical to the original training script.
    """
    input_layer = Input(shape=(input_dim,), name="input_features")
    encoded_1 = Dense(128, activation="relu", name="encoder_dense_1")(input_layer)
    encoded_2 = Dense(32, activation="relu", name="encoder_dense_2")(encoded_1)
    bottleneck = Dense(8, activation="relu", name="bottleneck_latent")(encoded_2)
    decoded_1 = Dense(32, activation="relu", name="decoder_dense_1")(bottleneck)
    decoded_2 = Dense(128, activation="relu", name="decoder_dense_2")(decoded_1)
    output_layer = Dense(input_dim, activation="linear", name="reconstructed_output")(decoded_2)

    autoencoder = Model(inputs=input_layer, outputs=output_layer, name="GridGuard_Autoencoder")
    autoencoder.compile(optimizer="adam", loss="mse")
    return autoencoder
