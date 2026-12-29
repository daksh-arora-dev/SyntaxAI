"use client";

import { Stage, Layer, Text } from "react-konva";

export function Canvas({ headline }: { headline: string }) {
  return (
    <Stage width={360} height={360} style={{ background: "white" }}>
      <Layer>
        <Text text={headline} x={24} y={24} width={312} fontSize={28} draggable />
      </Layer>
    </Stage>
  );
}
