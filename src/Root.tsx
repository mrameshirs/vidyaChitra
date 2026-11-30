import React from 'react';
import { Composition } from 'remotion';
import { DynamicScene } from './DynamicScene';

export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="EducationalScene"
      component={DynamicScene}
      durationInFrames={180}
      fps={30}
      width={1280}
      height={720}
    />
  );
};
